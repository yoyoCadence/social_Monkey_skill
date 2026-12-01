"""Regression cases for content selection, provenance, and caption coverage."""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import read_social as reader


class ReaderTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("numpy"), "NumPy required by local speech recognition")
    def test_machine_transcript_is_time_bounded_and_silence_stays_empty(self):
        model = Mock()
        model.return_value.transcribe.return_value = [
            SimpleNamespace(t0=12, t1=110, text=" Example spoken line. "),
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / "speech.wav"
            model_path = root / "local.bin"
            media.touch()
            model_path.touch()
            with patch.dict(sys.modules, {"pywhispercpp.model": SimpleNamespace(Model=model)}):
                with patch.object(reader, "run_media_tool", return_value=b"\x01\x00" * 16000):
                    result = reader.transcribe_media(media, model_path, "zh", 12.5, 1, 0)
                self.assertEqual(result["source"], "machine_transcription")
                self.assertEqual(result["status"], "transcript")
                self.assertEqual(result["language_hint"], "zh")
                self.assertEqual(result["segments"], [
                    {"start_ms": 12620, "end_ms": 13500, "text": "Example spoken line."},
                ])
                model.reset_mock()
                with patch.object(reader, "run_media_tool", return_value=b"\x00\x00" * 16000):
                    result = reader.transcribe_media(media, model_path, "en", 0, 1, 0)
                self.assertEqual(result["reason"], "digital_silence")
                self.assertEqual(result["segments"], [])
                model.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools required")
    def test_media_captions_keep_language_stream_order_and_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            english = root / "english.srt"
            chinese = root / "chinese.srt"
            english.write_text("1\n00:00:00,200 --> 00:00:00,900\nAn English line.\n", encoding="utf-8")
            chinese.write_text(
                "1\n00:00:00,500 --> 00:00:01,250\n這是中文。\n\n"
                "2\n00:00:01,500 --> 00:00:02,000\n下一句。\n",
                encoding="utf-8",
            )
            video = root / "two subtitle tracks.mkv"
            plain = root / "without subtitles.mp4"
            ffmpeg = ["ffmpeg", "-nostdin", "-v", "error"]
            subprocess.run([
                *ffmpeg, "-f", "lavfi", "-i", "color=s=32x32:d=3", "-c:v", "mpeg4", str(plain),
            ], capture_output=True, check=True, timeout=15)
            subprocess.run([
                *ffmpeg, "-i", str(plain), "-i", str(english), "-i", str(chinese),
                "-map", "0:v", "-map", "1:s", "-map", "2:s", "-c", "copy",
                "-metadata:s:s:0", "language=eng", "-metadata:s:s:1", "language=zho",
                "-metadata:s:s:1", "title=Traditional Chinese", str(video),
            ], capture_output=True, check=True, timeout=15)

            decision = reader.read_media_captions(video, None, 0, 1)
            self.assertEqual(decision["status"], "select_track")
            self.assertEqual([(t["index"], t["language"]) for t in decision["tracks"]], [(1, "eng"), (2, "zho")])
            first = reader.read_media_captions(video, 2, 0, 1)
            second = reader.read_media_captions(video, 2, first["next_offset"], 1)
            self.assertEqual(first["track"]["title"], "Traditional Chinese")
            self.assertEqual(first["source"], "embedded_subtitles")
            self.assertEqual(first["cues"], [{"start_ms": 500, "end_ms": 1250, "text": "這是中文。"}])
            self.assertEqual(second["cues"], [{"start_ms": 1500, "end_ms": 2000, "text": "下一句。"}])
            self.assertIsNone(second["next_offset"])
            self.assertEqual(reader.read_media_captions(plain, None, 0, 80)["reason"], "no_subtitle_streams")
            with self.assertRaisesRegex(ValueError, "stream index"):
                reader.read_media_captions(video, 0, 0, 80)
            single = root / "with subtitles.mp4"
            subprocess.run([
                *ffmpeg, "-i", str(plain), "-i", str(english), "-map", "0:v", "-map", "1:s",
                "-c:v", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng", str(single),
            ], capture_output=True, check=True, timeout=15)
            automatic = reader.read_media_captions(single, None, 0, 80)
            self.assertEqual(automatic["track"]["codec"], "mov_text")
            self.assertEqual(automatic["cues"], [{"start_ms": 200, "end_ms": 900, "text": "An English line."}])

    def test_facebook_share_and_group_selection(self):
        share = "https://l.facebook.com/l.php?u=https%3A%2F%2Fexample.org%2Fstory"
        self.assertEqual(reader.route_url(share), {"platform": "facebook", "kind": "share", "url": share})
        group = reader.route_url("https://m.facebook.com/groups/g/?multi_permalinks=123&comment_id=456")
        self.assertEqual(group["url"], "https://www.facebook.com/groups/g/?multi_permalinks=123&comment_id=456")
        self.assertEqual(group["kind"], "post")
        for path in ("/login/", "/groups/g/", "/watch/", "/"):
            self.assertEqual(reader.route_url("https://www.facebook.com" + path)["kind"], "page")

    def test_youtube_scope(self):
        link = "https://youtu.be/jNQXAC9IVRw?list=PL123&index=2&lc=comment&end=20&si=share#t=7"
        target = reader.route_url(link)
        fields = parse_qs(urlsplit(target["url"]).query)
        self.assertEqual(fields, {"v": ["jNQXAC9IVRw"], "list": ["PL123"], "index": ["2"],
                                  "lc": ["comment"], "end": ["20"], "t": ["7"]})
        self.assertEqual(reader.route_url("https://www.youtube.com/embed/videoseries?list=PL123")["kind"], "playlist")

    def test_youtube_conflicting_ids_and_extra_paths_keep_original_target(self):
        video_id = "jNQXAC9IVRw"
        another_id = "0w5hBQcFYaw"
        ambiguous = [
            f"https://www.youtube.com/watch?v={video_id}&v={another_id}",
            f"https://www.youtube.com/watch?v={video_id}&v=",
            f"https://youtu.be/{video_id}/extra",
            f"https://www.youtube.com/shorts/{video_id}/extra",
            f"https://www.youtube.com/live/{video_id}?v={another_id}",
        ]
        for url in ambiguous:
            with self.subTest(url=url):
                result = reader.route_url(url)
                self.assertEqual((result["kind"], result["url"]), ("page", url))
                self.assertNotIn("content_id", result)
        duplicate = reader.route_url(f"https://www.youtube.com/watch?v={video_id}&v={video_id}&t=12")
        self.assertEqual(duplicate["content_id"], video_id)
        self.assertEqual(parse_qs(urlsplit(duplicate["url"]).query), {"v": [video_id], "t": ["12"]})

    def test_instagram_named_permalink_and_share(self):
        reel = reader.route_url("https://www.instagram.com/nasa/reel/Dd1gQBsCWE8/?igsh=share&t=12")
        self.assertEqual(reel["kind"], "video")
        self.assertEqual(reel["content_id"], "Dd1gQBsCWE8")
        self.assertEqual(reel["url"], "https://www.instagram.com/nasa/reel/Dd1gQBsCWE8/?t=12")
        carousel = reader.route_url("https://www.instagram.com/nasa/p/Abcd_123/?img_index=2")
        self.assertEqual(carousel["kind"], "post")
        self.assertEqual(carousel["content_id"], "Abcd_123")
        self.assertTrue(carousel["url"].endswith("?img_index=2"))
        self.assertEqual(reader.route_url("https://www.instagram.com/share/reel/opaque/")["kind"], "share")

    def test_tiktok_player_input_identifies_media_without_assuming_video(self):
        url = "https://www.tiktok.com/player/v1/6718335390845095173?description=1"
        result = reader.route_url(url)
        self.assertEqual(result["kind"], "media")
        self.assertEqual(result["content_id"], "6718335390845095173")
        self.assertEqual(result["url"], url)
        self.assertEqual(reader.route_url(url.split("?")[0] + "/extra")["kind"], "page")

    def test_facebook_post_embed_keeps_original_comment_scope(self):
        cases = [("20531316728", "10154009990506729"), ("IMSSmx", "pfbid0123abcd")]
        for actor, post_id in cases:
            with self.subTest(post_id=post_id):
                href = f"https://www.facebook.com/{actor}/posts/{post_id}/"
                result = reader.route_url(href + "?comment_id=7&fbclid=tracking")
                self.assertEqual(result["content_id"], post_id)
                self.assertEqual(result["url"], href + "?comment_id=7")
                embed = urlsplit(result["embed_url"])
                self.assertEqual((embed.netloc, embed.path), ("www.facebook.com", "/plugins/post.php"))
                self.assertEqual(parse_qs(embed.query), {"href": [href], "show_text": ["true"]})
        for path in ("/groups/g/posts/123/", "/NASA/posts/123/extra", "/NASA/posts/not-an-id"):
            self.assertNotIn("embed_url", reader.route_url("https://www.facebook.com" + path))

    def test_bluesky_post_id_includes_actor_and_record_key(self):
        path = "/profile/bsky.app/post/3mehbtjykb22n"
        url = "https://bsky.app" + path
        result = reader.route_url(url)
        self.assertEqual(result["kind"], "post")
        self.assertEqual(result["content_id"], "at://bsky.app/app.bsky.feed.post/3mehbtjykb22n")
        did = reader.route_url(url.replace("/profile/bsky.app/", "/profile/did:plc:example/"))
        self.assertNotEqual(did["content_id"], result["content_id"])
        self.assertEqual(reader.route_url(url + "/liked-by")["kind"], "page")
        self.assertEqual(reader.route_url("https://bsky.app/profile/bsky.app")["kind"], "page")

    def test_styled_webvtt_cues_retain_speaker_and_escaped_text(self):
        with tempfile.TemporaryDirectory() as directory:
            track = Path(directory) / "styled.vtt"
            track.write_text(
                "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n"
                "<v.team Mira><b.highlight.bold>繁體</b> <i.note>口播</i> "
                "<c.red>字幕</c> &lt;b.highlight&gt;</v>\n",
                encoding="utf-8",
            )
            cues = reader.read_captions(track, 0, 80)["cues"]
            self.assertEqual(cues[0]["text"], "[Mira] 繁體 口播 字幕 <b.highlight>")

    def test_facebook_official_player_preserves_selected_video(self):
        cases = [
            ("https://www.facebook.com/reel/1665351285019129/?fbclid=track&comment_id=8",
             "1665351285019129", "https://www.facebook.com/reel/1665351285019129/"),
            ("https://www.facebook.com/NASA/videos/title/1408202287429345/",
             "1408202287429345", "https://www.facebook.com/NASA/videos/title/1408202287429345/"),
            ("https://m.facebook.com/watch/?v=123&t=7", "123", "https://www.facebook.com/watch/?v=123"),
        ]
        for url, video_id, expected_href in cases:
            with self.subTest(url=url):
                result = reader.route_url(url)
                self.assertEqual(result["content_id"], video_id)
                player = urlsplit(result["playback_url"])
                self.assertEqual((player.netloc, player.path), ("www.facebook.com", "/plugins/video.php"))
                self.assertEqual(parse_qs(player.query), {"href": [expected_href], "show_text": ["true"]})
        for url in ("https://www.facebook.com/watch/?v=123&v=456",
                    "https://www.facebook.com/share/r/example/", "https://www.facebook.com/reel/"):
            self.assertNotIn("playback_url", reader.route_url(url))

    def test_tiktok_official_player_uses_the_target_id(self):
        url = "https://www.tiktok.com/@author/video/7585930314946465027?comment_id=3"
        route = reader.route_url(url)
        self.assertEqual(route["url"], url)
        self.assertEqual(route["content_id"], "7585930314946465027")
        self.assertEqual(route["playback_url"], "https://www.tiktok.com/player/v1/7585930314946465027")
        self.assertNotIn("playback_url", reader.route_url("https://vm.tiktok.com/example/"))

    def test_selectors_on_other_platforms(self):
        cases = [
            ("https://instagram.com/p/abc/?img_index=2&comment_id=8&igsh=share", "img_index=2&comment_id=8"),
            ("https://threads.net/@a/post/abc?xmt=share#reply", "#reply"),
            ("https://www.tiktok.com/@u/video/123?comment_id=8&_r=1", "comment_id=8"),
        ]
        for link, selector in cases:
            with self.subTest(link=link):
                self.assertTrue(reader.route_url(link)["url"].endswith(selector))

    def test_threads_permalink_with_title_slug(self):
        base = "https://www.threads.net/@zuck/post/C4s6IiDL9rW/trending-now"
        result = reader.route_url(base + "/?xmt=share#reply")
        self.assertEqual(result["kind"], "post")
        self.assertEqual(result["content_id"], "C4s6IiDL9rW")
        self.assertEqual(result["url"], base.replace("threads.net", "threads.com") + "#reply")

    def test_nested_url_fields(self):
        for link in (
            "https://example.org/#section&access_token=sample",
            "https://example.org/#/reader?page=1&id_token=sample",
            "https://l.facebook.com/l.php?u=https%3A%2F%2Fexample.org%2F%3Ftoken%3Dsample",
            "https://example.org/?next=%2Fpost%3Fsession_id%3Dsample",
        ):
            with self.subTest(link=link), self.assertRaises(ValueError):
                reader.route_url(link)

    def test_x_attachment_and_subpages(self):
        source = "https://x.com/author/status/123"
        media = source + "/photo/2"
        self.assertEqual(reader.route_url(media)["url"], media)
        for suffix in ("/quotes", "/history", "/photo/2/other"):
            with self.subTest(suffix=suffix):
                self.assertEqual(reader.route_url(source + suffix)["url"], source + suffix)
                with self.assertRaises(ValueError):
                    reader.x_embed(source + suffix)

        html = ('<blockquote><p>One</p><blockquote><p>Quoted</p></blockquote><p>Two</p>'
                '<a href="https://x.com/author/status/123">date</a></blockquote>')
        with patch.object(reader, "build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(json.dumps({"html": html}).encode())
            result = reader.x_embed(media)
        self.assertEqual(result["status"], "excerpt")
        self.assertEqual(result["text"], "One\nTwo")
        self.assertEqual(result["url"], media)
        self.assertEqual(result["evidence_scope"], "parent_post_text")
        self.assertEqual(parse_qs(urlsplit(result["source"]).query)["url"], [source])
        parser = reader.XPostHTML("456")
        parser.feed(html)
        self.assertFalse(parser.excerpt)
        parser = reader.XPostHTML("123")
        parser.feed(html.replace("date</a>", 'date</a><a href="https://x.com/other/status/987">date</a>'))
        self.assertFalse(parser.excerpt)

    def test_caption_pages_and_speakers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.vtt"
            blocks = [f"{i}\n00:01.000 --> 00:02.000\n<v.first A>甲</v> <v B>乙</v>" for i in range(81)]
            path.write_text("WEBVTT\n\n" + "\n\n\n".join(blocks + ["invalid cue"]), encoding="utf-8")
            first = reader.read_captions(path, 0, 80)
            last = reader.read_captions(path, first["next_offset"], 80)
            self.assertEqual((len(first["cues"]), len(last["cues"]), last["next_offset"]), (80, 1, None))
            self.assertEqual(first["skipped_blocks"], 1)
            self.assertEqual(last["cues"][0]["text"], "[A] 甲 [B] 乙")
            path = path.with_suffix(".srt")
            path.write_text("1\r\n00:00:01,125 --> 00:00:02,500\r\n<i>中文</i>", encoding="utf-16")
            self.assertEqual(reader.read_captions(path, 0, 1)["cues"][0],
                             {"start_ms": 1125, "end_ms": 2500, "text": "中文"})


if __name__ == "__main__":
    unittest.main()
