"""Collect local media evidence with explicit origin and timing."""

import csv
import io
import json
import math
import re
import subprocess
from collections import defaultdict

from read_social import (VIDEO_FORMATS, read_captions, read_media_captions,
                         run_media_tool, transcribe_media)


IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}
CAPTIONS = {".vtt", ".srt"}
HAN = r"[\u3400-\u9fff\U00020000-\U000323af]"


def bounded_bytes(path, limit):
    with path.open("rb") as file:
        raw = file.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("The local file exceeds the supported size limit.")
    return raw


def run_bytes(command, timeout, data=None):
    try:
        return subprocess.run(command, input=data, stdin=subprocess.DEVNULL if data is None else None,
                              capture_output=True, check=True, timeout=timeout)
    except FileNotFoundError:
        raise ValueError(f"Install {command[0]} for this type of evidence.") from None
    except subprocess.TimeoutExpired:
        raise ValueError(f"{command[0]} timed out while reading the requested media.") from None
    except subprocess.CalledProcessError:
        raise ValueError(f"{command[0]} could not read the file with the requested options.") from None


def ocr_lines(raw, language):
    if not re.fullmatch(r"[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+){0,4}", language):
        raise ValueError("Use installed OCR languages such as eng or chi_tra+eng.")
    result = run_bytes(["tesseract", "stdin", "stdout", "-l", language,
                        "-c", "tessedit_create_tsv=1"], 30, data=raw)
    lines = defaultdict(list)
    for row in csv.DictReader(io.StringIO(result.stdout.decode("utf-8")), delimiter="\t"):
        word = row.get("text")
        if row.get("level") == "5" and word and word.strip():
            key = tuple(row[name] for name in ("page_num", "block_num", "par_num", "line_num"))
            lines[key].append(row)
    evidence = []
    for words in lines.values():
        left = min(int(word["left"]) for word in words)
        top = min(int(word["top"]) for word in words)
        right = max(int(word["left"]) + int(word["width"]) for word in words)
        bottom = max(int(word["top"]) + int(word["height"]) for word in words)
        confidence = round(sum(float(word["conf"]) for word in words) / len(words), 1)
        text = " ".join(word["text"] for word in words)
        text = re.sub(rf"(?<={HAN}) (?={HAN})", "", text)
        evidence.append({"kind": "image_ocr", "text": text,
                         "box": [left, top, right, bottom], "confidence": confidence})
    return evidence


def read_image(path, language):
    items = ocr_lines(bounded_bytes(path, 32 * 1024 * 1024), language or "eng")
    return ([{**item, "asset": path.name} for item in items],
            {"ocr_language": language or "eng", "limitations": ["ocr_text_only" if items else "no_readable_image_text"]})


def read_pdf(path, page_limit):
    if not 1 <= page_limit <= 100:
        raise ValueError("Use a PDF page limit from 1 to 100.")
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Select a PDF under 128 MiB.")
    pdf = str(path.resolve())
    info = run_media_tool(["pdfinfo", pdf], timeout=10).decode("utf-8", errors="replace")
    match = re.search(r"^Pages:\s+(\d+)\s*$", info, re.MULTILINE)
    if not match:
        raise ValueError("Could not establish the PDF page count.")
    total = int(match[1])
    stop = min(total, page_limit)
    raw = run_media_tool(["pdftotext", "-enc", "UTF-8", "-layout", "-f", "1", "-l", str(stop),
                          pdf, "-"], timeout=30)
    pages = raw.decode("utf-8").split("\f")
    evidence = [{"kind": "pdf_text", "page": i, "text": page.strip("\n")}
                for i, page in enumerate(pages[:stop], 1) if page.strip()]
    limitations = []
    if stop < total:
        limitations.append("pdf_page_limit")
    if len(evidence) < stop:
        limitations.append("pdf_pages_without_extractable_text")
    return evidence, {"pdf_pages_examined": stop, "pdf_total_pages": total, "limitations": limitations}


def caption_sections(result, origin):
    return [{**cue, "kind": "caption", "origin": origin} for cue in result.get("cues", [])]


def read_caption_file(path):
    result = read_captions(path, 0, None)
    limitations = []
    if result["skipped_blocks"]:
        limitations.append("skipped_caption_blocks")
    if not result["cues"]:
        limitations.append("no_readable_captions")
    return caption_sections(result, "provided_subtitle_file"), {
        "caption_format": result["format"], "limitations": limitations,
    }


def capture_frames(path, requested_times, frame_dir, ocr_language):
    if not 1 <= len(requested_times) <= 12 or any(not math.isfinite(t) or t < 0 for t in requested_times):
        raise ValueError("Provide 1–12 nonnegative frame times in seconds.")
    if frame_dir.exists():
        raise FileExistsError("Choose a new directory for the frame images.")
    container = VIDEO_FORMATS[path.suffix.lower().lstrip(".")]
    options = ["-protocol_whitelist", "file", "-f", container, "-i", str(path.resolve())]
    meta = json.loads(run_media_tool(["ffprobe", "-v", "error", "-show_entries",
                                     "format=start_time,duration", "-of", "json", *options], timeout=15))
    format_meta = meta.get("format", {})
    start = float(format_meta.get("start_time", "0").replace("N/A", "0"))
    duration = float(format_meta.get("duration", "nan").replace("N/A", "nan"))
    frames = []
    for requested in sorted({round(t * 1000) for t in requested_times}):
        if math.isfinite(duration) and requested >= round(duration * 1000):
            raise ValueError("A requested frame time is outside the video.")
        absolute_time = start + requested / 1000
        seek = max(0, requested / 1000 - 3)
        filters = f"select=gte(t\\,{absolute_time:.6f}),showinfo,scale=w='min(1280,iw)':h=-1"
        result = run_bytes([
            "ffmpeg", "-nostdin", "-hide_banner", "-v", "info", "-ss", str(seek), "-copyts", *options,
            "-map", "0:v:0", "-an", "-sn", "-vf", filters, "-frames:v", "1", "-threads:v", "1",
            "-c:v", "png", "-f", "image2pipe", "pipe:1",
        ], timeout=30)
        match = re.search(rb"\bn:\s*0\s+pts:\s*-?\d+\s+pts_time:([-+0-9.eE]+)", result.stderr)
        if not match or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("A frame or its actual timestamp could not be verified.")
        observed = max(0, round((float(match[1]) - start) * 1000))
        asset = f"frame-{requested:010}.png"
        evidence = [{"kind": "frame", "start_ms": observed, "requested_ms": requested, "asset": asset, "text": ""}]
        if ocr_language:
            evidence.extend({**line, "kind": "frame_ocr", "start_ms": observed, "asset": asset}
                            for line in ocr_lines(result.stdout, ocr_language))
        frames.append((asset, result.stdout, evidence))
    frame_dir.mkdir(mode=0o700)
    for asset, raw, _ in frames:
        (frame_dir / asset).write_bytes(raw)
    return [section for _, _, evidence in frames for section in evidence]


def read_av(path, options, is_video):
    evidence, limitations = [], []
    coverage = {"limitations": limitations}
    if is_video:
        result = read_media_captions(path, options.track, 0, None)
        if result.get("track"):
            coverage["caption_track"] = result["track"]
        evidence.extend(caption_sections(result, "embedded_subtitles"))
        if result["status"] == "select_track":
            coverage["available_subtitle_tracks"] = result["tracks"]
            limitations.append("choose_subtitle_track")
        elif not result.get("cues"):
            limitations.append(result.get("reason", "no_readable_captions"))
        if result.get("skipped_blocks"):
            limitations.append("skipped_caption_blocks")
        if result.get("track", {}).get("forced"):
            limitations.append("forced_subtitle_track")
        limitations.append("visual_sample_only" if options.frame_time else "no_visual_samples")
        if options.frame_time:
            evidence.extend(capture_frames(path, options.frame_time, options.frame_dir, options.ocr_language))
            coverage["frame_directory"] = options.frame_dir.name
    if options.model:
        speech = transcribe_media(path, options.model, options.language, options.start,
                                  options.duration, options.audio_track)
        coverage["audio_range_ms"] = [speech["audio_start_ms"], speech["audio_end_ms"]]
        evidence.extend({**segment, "kind": "speech", "origin": "machine_transcription"}
                        for segment in speech["segments"])
        if speech["status"] != "transcript":
            limitations.append(speech["reason"])
    else:
        limitations.append("speech_not_transcribed" if is_video else "speech_model_required")
    return evidence, coverage
