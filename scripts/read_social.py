#!/usr/bin/env python3
"""Route public links and read shared chats, article HTML, X excerpts, and captions."""

import argparse
import json
import math
import re
import subprocess
from html import unescape
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import article_reader
import chatgpt_reader
import claude_reader


PLATFORMS = {
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
    "x": ("x.com", "twitter.com"),
    "threads": ("threads.com", "threads.net"),
    "instagram": ("instagram.com",),
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "tiktok": ("tiktok.com",),
    "reddit": ("reddit.com", "redd.it"),
    "bluesky": ("bsky.app",),
}
X_STATUS = re.compile(r"/(?:i/web|[A-Za-z0-9_]{1,15})/status/([0-9]{1,25})(?:/|$)")
SECRET_PARAM = re.compile(
    r"^(?:access_token|refresh_token|id_token|auth|auth_token|authorization|api_key|token|signature|sig|"
    r"session(?:_?id)?|invite(?:_?token|_?code)?|code|key|x-amz-.+|x-goog-.+)$", re.I
)
CAPTION_TIME = r"(?:\d{2,}:)?[0-5]\d:[0-5]\d[.,]\d{3}"
CUE_TIMING = re.compile(rf"^({CAPTION_TIME})\s+-->\s+({CAPTION_TIME})(?:\s+.*)?$")
CUE_MARKUP = re.compile(
    r"</?(?:b|i|u|s|c|v|lang|ruby|rt|font)(?:\.[^\s.<>]+)*(?:\s+[^>]*)?>"
    r"|<\d{2}:\d{2}(?::\d{2})?\.\d{3}>",
    re.I,
)
X_PUBLISH = "https://publish.x.com/oembed"
MAX_INPUT_BYTES = 2_000_000
VIDEO_FORMATS = {"mp4": "mov", "m4v": "mov", "mov": "mov", "mkv": "matroska", "webm": "matroska"}
AUDIO_FORMATS = {"wav": "wav", "mp3": "mp3", "m4a": "mov", "flac": "flac", "ogg": "ogg", "opus": "ogg"}
TEXT_SUBTITLE_CODECS = {"subrip", "webvtt", "ass", "ssa", "mov_text", "text"}


def belongs_to(host, domain):
    return host == domain or host.endswith("." + domain)


def keep_selectors(query, omit):
    return [(key, value) for key, value in query
            if key not in omit and not key.startswith("utm_")]


def check_public_url(url, depth=0):
    """Check URL fields before returning or handing off share links."""
    if depth > 4:
        raise ValueError("Use the direct public permalink instead of nested redirects.")
    if "\\" in url or any(ord(char) < 32 or ord(char) == 127 for char in url):
        raise ValueError("Use a public permalink without control characters.")
    parts = urlsplit(url)
    if parts.username is not None or parts.password is not None:
        raise ValueError("Use a public permalink without credentials.")
    # Hash-routed clients can put a query after a fragment path.
    fragment_query = parts.fragment.split("?", 1)[-1]
    for fields in (parts.query, fragment_query):
        for key, value in parse_qsl(fields, keep_blank_values=True, max_num_fields=100):
            if SECRET_PARAM.fullmatch(key):
                raise ValueError("The URL may contain a credential. Use the public permalink.")
            if value.lower().startswith(("https://", "http://", "//", "/")):
                check_public_url(value, depth + 1)


def route_url(url):
    if any(character.isspace() for character in url) or "\\" in url:
        raise ValueError("Use the original, URL-encoded public permalink.")
    check_public_url(url)
    parts = urlsplit(url)
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme not in {"http", "https"} or not host or "." not in host:
        raise ValueError("Provide an absolute public HTTP(S) URL.")
    if parts.port not in {None, 80, 443}:
        raise ValueError("Use a standard public permalink without credentials.")
    query = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100)

    path = parts.path or "/"
    if host in chatgpt_reader.HOSTS:
        return chatgpt_reader.route_chatgpt(path, url)
    if host in claude_reader.HOSTS:
        return claude_reader.route_claude(path, url)
    platform = next(
        (
            name for name, domains in PLATFORMS.items()
            if any(belongs_to(host, domain) for domain in domains)
        ),
        "web",
    )
    result = {"platform": platform, "kind": "page", "url": url}

    if platform == "x":
        match = X_STATUS.match(path)
        if match:
            status_id = match.group(1)
            status_path = path[:match.end()].rstrip("/")
            suffix = path[len(status_path):].rstrip("/")
            media = re.fullmatch(r"/(video|photo)/([1-9][0-9]{0,3})", suffix)
            if suffix and not media:
                return result
            result.update(
                kind="post", content_id=status_id, url=f"https://x.com{status_path}"
            )
            if media:
                result["post_url"] = result["url"]
                result["url"] += suffix
                result["attachment"] = media.group(1)
                result["attachment_index"] = int(media.group(2))
            return result
        if re.match(r"/(?:i|[A-Za-z0-9_]{1,15})/article/[^/]+", path):
            result.update(kind="article", url=f"https://x.com{path.rstrip('/')}")
    elif platform == "facebook":
        if (belongs_to(host, "fb.watch") or path.startswith(("/share/", "/sharer/"))
                or path in {"/l.php", "/sharer.php"}):
            result["kind"] = "share"
        elif host in {"m.facebook.com", "mbasic.facebook.com", "www.facebook.com", "facebook.com"}:
            keys = {key for key, _ in query}
            if re.search(r"(?:^|/)(?:videos?|reels?)/[^/]+", path) or (
                path.rstrip("/") in {"/watch", "/video.php"} and keys.intersection({"v", "id"})
            ):
                kind = "video"
            elif (re.search(r"/(?:posts|permalink)/[^/]+", path)
                  or path in {"/permalink.php", "/story.php", "/photo.php", "/photo/"}
                  and keys.intersection({"fbid", "story_fbid"})
                  or path.startswith("/groups/") and "multi_permalinks" in keys):
                kind = "post"
            else:
                return result
            result.update(
                kind=kind,
                url=urlunsplit(("https", "www.facebook.com", path,
                                urlencode(keep_selectors(query, {"mibextid", "fbclid"})),
                                parts.fragment)),
            )
            if kind == "video":
                video = re.search(r"/(?:reels?|videos?)/(?:[^/]+/)?([0-9]+)/?$", path)
                if video:
                    video_id = video.group(1)
                    permalink = f"https://www.facebook.com{path}"
                else:
                    video_ids = {value for key, value in query if key in {"v", "id"}}
                    if (path.rstrip("/") not in {"/watch", "/video.php"} or len(video_ids) != 1
                            or not re.fullmatch(r"[0-9]+", next(iter(video_ids)))):
                        return result
                    video_id = next(iter(video_ids))
                    permalink = "https://www.facebook.com/watch/?" + urlencode({"v": video_id})
                result.update(
                    content_id=video_id,
                    playback_url="https://www.facebook.com/plugins/video.php?" +
                    urlencode({"href": permalink, "show_text": "true"}),
                )
            elif (post := re.fullmatch(r"/[A-Za-z0-9._-]+/posts/([0-9]+|pfbid[A-Za-z0-9_-]+)/?", path)):
                permalink = f"https://www.facebook.com{path}"
                result.update(
                    content_id=post.group(1),
                    embed_url="https://www.facebook.com/plugins/post.php?" +
                    urlencode({"href": permalink, "show_text": "true"}),
                )
    elif platform == "youtube":
        if path.rstrip("/") == "/embed/videoseries":
            result["kind"] = "playlist"
            return result
        query_ids = {value for key, value in query if key == "v"}
        video_id_pattern = r"[A-Za-z0-9_-]{11}"
        if belongs_to(host, "youtu.be"):
            match = re.fullmatch(rf"/({video_id_pattern})/?", path)
        else:
            match = re.fullmatch(rf"/(?:shorts|embed|live|v)/({video_id_pattern})/?", path)
        if match:
            video_id = match.group(1)
        elif path in {"/watch", "/watch/"} and not belongs_to(host, "youtu.be") and len(query_ids) == 1:
            video_id = next(iter(query_ids))
        else:
            return result
        if re.fullmatch(video_id_pattern, video_id) and (not query_ids or query_ids == {video_id}):
            selectors = keep_selectors(query, {"v", "si", "feature"})
            fragment = parts.fragment
            if (not {"start", "t"}.intersection(key for key, _ in selectors)
                    and re.fullmatch(r"t=[0-9hms]+", fragment)):
                selectors.extend(parse_qsl(fragment))
                fragment = ""
            result.update(
                kind="video", content_id=video_id,
                url=urlunsplit(("https", "www.youtube.com", "/watch",
                                urlencode([("v", video_id), *selectors]), fragment)),
            )
    elif platform == "threads":
        post = re.fullmatch(r"/@[^/]+/post/([A-Za-z0-9_-]+)(?:/[^/]+)?/?", path)
        if post:
            result.update(
                kind="post", content_id=post.group(1),
                url=urlunsplit(("https", "www.threads.com", path.rstrip("/"),
                                urlencode(keep_selectors(query, {"xmt"})), parts.fragment)),
            )
    elif platform == "instagram":
        if path.startswith("/share/"):
            result["kind"] = "share"
        elif (post := re.fullmatch(r"/(?:(?P<actor>[A-Za-z0-9._]+)/)?(?P<surface>p|reel|reels|tv)/"
                                   r"(?P<id>[A-Za-z0-9_-]+)/?", path)):
            surface = "reel" if post["surface"] == "reels" else post["surface"]
            normalized = path[:post.start("surface")] + surface + path[post.end("surface"):]
            keep = keep_selectors(query, {"igsh", "igshid"})
            result.update(
                kind="post" if surface == "p" else "video",
                content_id=post["id"],
                url=urlunsplit(("https", "www.instagram.com", normalized, urlencode(keep), parts.fragment)),
            )
    elif platform == "tiktok":
        if host in {"vm.tiktok.com", "vt.tiktok.com"} or path.startswith("/t/"):
            result["kind"] = "share"
        elif (post := re.fullmatch(r"/@[^/]+/(video|photo)/([0-9]+)/?", path)):
            result.update(
                kind="video" if post.group(1) == "video" else "post",
                content_id=post.group(2),
                playback_url=f"https://www.tiktok.com/player/v1/{post.group(2)}",
                url=urlunsplit(("https", "www.tiktok.com", path.rstrip("/"),
                                urlencode(keep_selectors(query, {"_t", "_r", "is_from_webapp"})),
                                parts.fragment)),
            )
        elif (player := re.fullmatch(r"/player/v1/([0-9]+)/?", path)):
            result.update(kind="media", content_id=player.group(1))
    elif platform == "bluesky":
        if (post := re.fullmatch(r"/profile/([A-Za-z0-9._:-]+)/post/([2-7a-z]{13})/?", path)):
            actor, record_key = post.groups()
            result.update(kind="post", content_id=f"at://{actor}/app.bsky.feed.post/{record_key}")

    return result


class XPostHTML(HTMLParser):
    """Keep the top-level post paragraph and check its own permalink."""

    def __init__(self, status_id):
        super().__init__(convert_charrefs=True)
        self.status_id = status_id
        self.depth = 0
        self.in_paragraph = False
        self.ignored = None
        self.text = []
        self.attribution_ids = set()
        self.excerpt = ""

    def handle_starttag(self, tag, attrs):
        if self.ignored:
            return
        if tag in {"script", "style"}:
            self.ignored = tag
        elif tag == "blockquote":
            self.depth += 1
            if self.depth == 1:
                self.text = []
                self.attribution_ids.clear()
        elif self.depth == 1:
            if tag == "p":
                if self.text:
                    self.text.append("\n")
                self.in_paragraph = True
            elif tag == "br" and self.in_paragraph:
                self.text.append("\n")
            elif tag == "a" and not self.in_paragraph:
                href = dict(attrs).get("href") or ""
                try:
                    parsed = urlsplit(href)
                except ValueError:
                    return
                match = X_STATUS.fullmatch(parsed.path)
                if match and parsed.hostname in {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}:
                    self.attribution_ids.add(match.group(1))

    def handle_endtag(self, tag):
        if self.ignored:
            if self.ignored == tag:
                self.ignored = None
        elif tag == "p" and self.depth == 1:
            self.in_paragraph = False
        elif tag == "blockquote" and self.depth:
            self.depth -= 1
            if self.depth == 0:
                self.in_paragraph = False
                if self.attribution_ids == {self.status_id} and not self.excerpt:
                    self.excerpt = "\n".join(
                        line.strip() for line in "".join(self.text).splitlines()
                    ).strip()

    def handle_data(self, data):
        if not self.ignored and self.depth == 1 and self.in_paragraph:
            self.text.append(data)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def x_embed(url):
    source = route_url(url)
    if source["platform"] != "x" or not source.get("content_id"):
        raise ValueError("X Publish requires a public X status permalink.")

    endpoint = X_PUBLISH + "?" + urlencode({
        "url": source.get("post_url", source["url"]), "omit_script": "true", "hide_thread": "true",
    })
    result = {"url": source["url"], "source": endpoint, "status": "unavailable"}
    if "attachment" in source:
        result.update(post_url=source["post_url"], evidence_scope="parent_post_text")
    request = Request(endpoint, headers={"Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=6) as response:
            raw = response.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            return {**result, "reason": "response_too_large"}
        payload = json.loads(raw)
    except HTTPError as error:
        return {**result, "reason": "rate_limited" if error.code == 429 else "http_error",
                "http_status": error.code}
    except (HTTPException, OSError):
        return {**result, "reason": "network_unavailable"}
    except (UnicodeDecodeError, ValueError):
        return {**result, "reason": "invalid_response"}

    markup = payload.get("html") if isinstance(payload, dict) else None
    if not isinstance(markup, str):
        return {**result, "reason": "missing_embed"}
    parser = XPostHTML(source["content_id"])
    parser.feed(markup)
    parser.close()
    if not parser.excerpt:
        return {**result, "reason": "no_matching_post_text"}
    return {**result, "status": "excerpt", "text": parser.excerpt}


def parse_timestamp(value):
    whole, fraction = re.split(r"[.,]", value)
    seconds = 0
    for field in whole.split(":"):
        seconds = seconds * 60 + int(field)
    return seconds * 1000 + int(fraction)


def validate_page(offset, limit):
    if limit is None and offset == 0:
        return
    if offset < 0 or limit is None or not 1 <= limit <= 250:
        raise ValueError("Use a nonnegative offset and a limit from 1 to 250.")


def read_chatgpt(url, export, offset, limit):
    validate_page(offset, limit)
    source = route_url(url)
    if source["kind"] == "chatgpt_conversation":
        if export is not None:
            return chatgpt_reader.read_export(source, export, offset, limit)
        return {"url": source["url"], "status": "unavailable",
                "reason": "requires_authorized_source", "messages": []}
    if source["kind"] != "chatgpt_share":
        raise ValueError("Provide a ChatGPT /share/ link or a /c/ conversation link.")
    if export is not None:
        raise ValueError("Use the original ChatGPT /c/ conversation link with --export.")
    return chatgpt_reader.read_share(source, build_opener(NoRedirect()), offset, limit)


def read_claude(url, snapshot, offset, limit):
    validate_page(offset, limit)
    source = route_url(url)
    if source["kind"] == "claude_conversation":
        return {"url": source["url"], "status": "unavailable",
                "reason": "requires_authorized_source", "messages": []}
    if source["kind"] != "claude_share":
        raise ValueError("Provide a Claude /share/ link or an original /chat/ link.")
    opener = None if snapshot is not None else build_opener(NoRedirect())
    return claude_reader.read_share(source, opener, snapshot, offset, limit)


def read_captions(path, offset, limit):
    validate_page(offset, limit)
    if not path.is_file() or path.suffix.lower() not in {".vtt", ".srt"}:
        raise ValueError("Provide a local WebVTT (.vtt) or SubRip (.srt) file.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("The caption file exceeds 2 MB. Split it into time ranges.")

    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        if not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise ValueError("Use UTF-8 or UTF-16 with a byte order mark.") from None
        content = raw.decode("utf-16")

    content = content.replace("\r\n", "\n").replace("\r", "\n").strip()
    cues = []
    skipped_blocks = 0
    for block in re.split(r"\n(?:[ \t]*\n)+", content):
        lines = block.splitlines()
        if not lines or re.match(r"^(?:WEBVTT|NOTE|STYLE|REGION)(?:\s|$)", lines[0]):
            continue
        for index, line in enumerate(lines[:2]):
            timing = CUE_TIMING.fullmatch(line.strip())
            if timing:
                break
        else:
            skipped_blocks += 1
            continue
        start, end = (parse_timestamp(value) for value in timing.groups())
        cue_text = re.sub(r"<br\s*/?>", "\n", "\n".join(lines[index + 1:]), flags=re.I)
        if path.suffix.lower() == ".vtt":
            cue_text = re.sub(r"<v(?:\.[^\s>]+)*\s+([^>]+)>", r"[\1] ", cue_text, flags=re.I)
        text = unescape(CUE_MARKUP.sub("", cue_text)).strip()
        if start >= end or not text:
            skipped_blocks += 1
            continue
        cues.append({"start_ms": start, "end_ms": end, "text": text})

    end = None if limit is None else offset + limit
    page = cues[offset:end]
    return {
        "status": "captions" if page else "unavailable",
        "format": path.suffix[1:].lower(),
        "total_cues": len(cues),
        "skipped_blocks": skipped_blocks,
        "next_offset": end if end is not None and end < len(cues) else None,
        "cues": page,
    }


def run_media_tool(command, timeout):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, check=True, timeout=timeout).stdout
    except FileNotFoundError:
        raise ValueError(f"Install {command[0]} to read the local media.") from None
    except subprocess.TimeoutExpired:
        raise ValueError(f"{command[0]} timed out while reading the local media.") from None
    except subprocess.CalledProcessError:
        raise ValueError(f"{command[0]} could not read the requested local media or track.") from None


def read_media_captions(path, stream, offset, limit):
    validate_page(offset, limit)
    container = VIDEO_FORMATS.get(path.suffix.lower().lstrip("."))
    if not container or not path.is_file():
        raise ValueError("Provide a local MP4, M4V, MOV, MKV, or WebM video file.")
    input_options = ["-protocol_whitelist", "file", "-f", container, "-i", str(path.resolve())]
    raw = run_media_tool([
        "ffprobe", "-v", "error", "-select_streams", "s",
        "-show_entries", "stream=index,codec_name:stream_disposition=default,forced,hearing_impaired:stream_tags=language,title",
        "-of", "json", *input_options,
    ], timeout=15)

    tracks = []
    for item in json.loads(raw)["streams"]:
        tags = item.get("tags", {})
        flags = item.get("disposition", {})
        language = tags.get("language")
        tracks.append({
            "index": item["index"],
            "codec": item.get("codec_name"),
            "language": language if language != "und" else None,
            "title": tags.get("title"),
            "default": bool(flags.get("default")),
            "forced": bool(flags.get("forced")),
            "hearing_impaired": bool(flags.get("hearing_impaired")),
            "text_track": item.get("codec_name") in TEXT_SUBTITLE_CODECS,
        })

    if stream is None:
        candidates = [track for track in tracks if track["text_track"] and not track["forced"]]
        if not tracks:
            return {"status": "unavailable", "reason": "no_subtitle_streams", "tracks": tracks}
        if not any(track["text_track"] for track in tracks):
            return {"status": "unavailable", "reason": "unsupported_subtitle_codec", "tracks": tracks}
        if len(candidates) != 1:
            return {"status": "select_track", "tracks": tracks}
        track = candidates[0]
    else:
        track = next((entry for entry in tracks if entry["index"] == stream), None)
        if track is None:
            raise ValueError("The requested stream index is not an embedded subtitle track.")
        if not track["text_track"]:
            return {"status": "unavailable", "reason": "unsupported_subtitle_codec", "tracks": tracks}

    with TemporaryDirectory() as tmp:
        captions = Path(tmp) / "track.vtt"
        run_media_tool([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", *input_options,
            "-map", f"0:{track['index']}", "-c:s", "webvtt",
            "-fs", str(MAX_INPUT_BYTES + 1), str(captions),
        ], timeout=45)
        page = read_captions(captions, offset, limit)

    return {**page, "source": "embedded_subtitles", "track": track, "tracks": tracks}


def transcribe_media(path, model_path, language, start, duration, audio_track):
    formats = {**VIDEO_FORMATS, **AUDIO_FORMATS}
    container = formats.get(path.suffix.lower().lstrip("."))
    if not container or not path.is_file():
        raise ValueError("Provide a supported local audio or video file.")
    if model_path.suffix.lower() != ".bin" or not model_path.is_file():
        raise ValueError("Provide the path to an installed Whisper GGML .bin model.")
    if not math.isfinite(start) or start < 0 or not 0 < duration <= 300 or audio_track < 0:
        raise ValueError("Use a nonnegative start and audio track, and a duration of up to 300 seconds.")
    if not re.fullmatch(r"auto|[a-z]{2,3}", language):
        raise ValueError("Use an ISO language code such as zh or en, or auto.")

    try:
        import numpy as np
        from pywhispercpp.model import Model
    except ImportError:
        raise ValueError("Install pywhispercpp and its dependencies for local transcription.") from None
    pcm = run_media_tool([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror",
        "-ss", str(start), "-protocol_whitelist", "file", "-f", container,
        "-i", str(path.resolve()), "-map", f"0:a:{audio_track}",
        "-t", str(duration), "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1",
    ], timeout=60)
    samples = np.frombuffer(pcm, dtype="<i2")
    start_ms = round(start * 1000)
    end_ms = start_ms + len(samples) // 16
    result = {
        "status": "unavailable", "source": "machine_transcription",
        "model": model_path.name,
        "language_hint": language, "audio_track": audio_track,
        "audio_start_ms": start_ms, "audio_end_ms": end_ms, "segments": [],
    }
    if not samples.any():
        return {**result, "reason": "no_audio_in_range" if not len(samples) else "digital_silence"}

    try:
        model = Model(str(model_path.resolve()), print_progress=False, print_realtime=False,
                      print_timestamps=False, redirect_whispercpp_logs_to=None)
        decoded = model.transcribe(samples.astype(np.float32) / 32768.0, language=language)
    except RuntimeError:
        raise ValueError("Whisper could not load the model or transcribe the requested audio.") from None
    for segment in decoded:
        text = segment.text.strip()
        segment_start = max(start_ms, start_ms + segment.t0 * 10)
        segment_end = min(end_ms, start_ms + segment.t1 * 10)
        if text and segment_start < segment_end:
            result["segments"].append({"start_ms": segment_start, "end_ms": segment_end, "text": text})
    if result["segments"]:
        result["status"] = "transcript"
        return result
    return {**result, "reason": "no_speech_segments"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("route", "x-embed"):
        commands.add_parser(name).add_argument("url")
    for name in ("chatgpt", "claude"):
        chat = commands.add_parser(name, help=f"Read a {name} shared conversation.")
        chat.add_argument("--offset", type=int, default=0)
        chat.add_argument("--limit", type=int, default=20)
        chat.add_argument("--index", action="store_true", help="Show message previews instead of bodies.")
        chat.add_argument("url")
        if name == "chatgpt":
            chat.add_argument("--export", type=Path, help="Local ChatGPT data export ZIP or JSON.")
        else:
            chat.add_argument("--snapshot", type=Path, help="User-provided Claude public snapshot JSON.")
    export = commands.add_parser("chatgpt-select", help="Save only one conversation's visible text locally.")
    export.add_argument("--export", type=Path, required=True, help="ChatGPT data export ZIP or conversation JSON.")
    export.add_argument("--output", type=Path, required=True, help="New JSON file to write.")
    export.add_argument("url", help="The original ChatGPT /c/ conversation link.")
    article = commands.add_parser("article", help="Read one article or main region from supplied HTML.")
    article.add_argument("--offset", type=int, default=0)
    article.add_argument("--limit", type=int, default=30)
    article.add_argument("path", type=Path)
    for name in ("captions", "media-captions"):
        captions = commands.add_parser(name)
        captions.add_argument("--offset", type=int, default=0)
        captions.add_argument("--limit", type=int, default=80)
        captions.add_argument("path", type=Path)
        if name == "media-captions":
            captions.add_argument("--stream", type=int, help="Absolute subtitle stream index from ffprobe.")
    speech = commands.add_parser("transcribe")
    speech.add_argument("--model", type=Path, required=True, help="Path to an installed Whisper GGML model.")
    speech.add_argument("--language", default="auto")
    speech.add_argument("--start", type=float, default=0, help="Start time in seconds.")
    speech.add_argument("--duration", type=float, default=120, help="Duration in seconds, up to 300.")
    speech.add_argument("--audio-track", type=int, default=0, help="Zero-based audio track ordinal.")
    speech.add_argument("path", type=Path)
    args = parser.parse_args()

    try:
        if args.command == "route":
            result = route_url(args.url)
        elif args.command in ("chatgpt", "claude"):
            if args.command == "chatgpt":
                result = read_chatgpt(args.url, args.export, args.offset, args.limit)
            else:
                result = read_claude(args.url, args.snapshot, args.offset, args.limit)
            if args.index and result["status"] in ("transcript", "partial"):
                result["output"] = "message_index"
                result["messages"] = [
                    {"role": message["role"], "id": message["id"], "offset": offset,
                     "characters": len(message["text"]), "preview": message["text"][:120]}
                    for offset, message in enumerate(result["messages"], start=args.offset)
                ]
        elif args.command == "chatgpt-select":
            source = route_url(args.url)
            if source["kind"] != "chatgpt_conversation":
                raise ValueError("Use the original ChatGPT /c/ conversation link with chatgpt-select.")
            result = chatgpt_reader.select_export(source, args.export, args.output)
        elif args.command == "article":
            validate_page(args.offset, args.limit)
            result = article_reader.read_article(args.path, args.offset, args.limit)
        elif args.command == "x-embed":
            result = x_embed(args.url)
        elif args.command == "media-captions":
            result = read_media_captions(args.path, args.stream, args.offset, args.limit)
        elif args.command == "transcribe":
            result = transcribe_media(args.path, args.model, args.language, args.start, args.duration, args.audio_track)
        else:
            result = read_captions(args.path, args.offset, args.limit)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
