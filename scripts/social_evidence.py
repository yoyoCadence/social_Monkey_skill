#!/usr/bin/env python3
"""Read one source, search captured evidence, and create cited handoffs."""

import argparse
import json
import re
from pathlib import Path

import article_reader
import evidence_record
import media_evidence
import read_social


CHATGPT = {"chatgpt_share", "chatgpt_conversation"}
CLAUDE = {"claude_share", "claude_conversation"}


def recovery(route, reason):
    if reason == "upstream_unavailable" and route["kind"] == "chatgpt_share":
        return ["share_selected_reply", "provide_selected_export"]
    if route["platform"] == "chatgpt":
        return ["provide_selected_export", "paste_authorized_text"]
    if route["platform"] == "claude":
        return ["provide_matching_snapshot", "paste_authorized_text"]
    return ["provide_authorized_html_or_media", "paste_authorized_text"]


def read_conversation(route, path):
    if route["kind"] in CHATGPT:
        result = read_social.read_chatgpt(route["url"], path, 0, None)
    else:
        result = read_social.read_claude(route["url"], path, 0, None)
    source = {**route, "title": result.get("title"), "acquisition": result.get("source")}
    messages = [{"kind": "message", "message_number": i, "role": message["role"], "text": message["text"]}
                for i, message in enumerate(result["messages"], 1)]
    limits = {key: result[key] for key in ("reason", "http_status", "limitations", "evidence_scope")
              if key in result}
    if not messages:
        return evidence_record.create(source, "unavailable", **limits,
                                      next_actions=recovery(route, result.get("reason")))
    status = "partial" if result["status"] == "partial" else "text"
    return evidence_record.create(source, status, messages, **limits)


def read_attachment(route, path, options):
    source = {**route, "file": path.name, "acquisition": "provided_file"}
    suffix = path.suffix.lower()
    if not path.is_file():
        raise ValueError("Provide an existing local file.")
    is_video = suffix.lstrip(".") in read_social.VIDEO_FORMATS
    is_audio = suffix.lstrip(".") in read_social.AUDIO_FORMATS
    if options.frame_time and not is_video:
        raise ValueError("Frame sampling requires a local video.")
    if options.model and not (is_video or is_audio):
        raise ValueError("Speech transcription requires a local video or audio file.")

    if suffix in media_evidence.CAPTIONS:
        sections, coverage = media_evidence.read_caption_file(path)
    elif suffix in media_evidence.IMAGES:
        sections, coverage = media_evidence.read_image(path, options.ocr_language)
    elif is_video or is_audio:
        sections, coverage = media_evidence.read_av(path, options, is_video)
    elif suffix == ".pdf":
        sections, coverage = media_evidence.read_pdf(path, options.pdf_pages)
    elif suffix in {".html", ".htm"}:
        article = article_reader.read_article(path, 0, None, include_tables=True)
        source["title"] = article["title"]
        sections = [{"kind": "article_text", "text": block} for block in article["blocks"]]
        for table in article.get("tables", []):
            sections.append({"kind": "html_table", "rows": table, "text": "\n".join(
                " | ".join(cell["text"] for cell in row) for row in table
            )})
        coverage = {"reason": article.get("reason")} if article["status"] == "unavailable" else {}
    elif suffix in {".txt", ".md"}:
        body = media_evidence.bounded_bytes(path, 8 * 1024 * 1024).decode("utf-8-sig")
        # blank lines (even with spaces, or several in a row) separate paragraphs; no paragraph starts or ends blank
        sections = [{"kind": "provided_text", "text": text.strip()}
                    for text in re.split(r"\n\s*\n", body) if text.strip()]
        coverage = {}
    else:
        return evidence_record.create(source, "unavailable", reason="unsupported_file_type",
                                      next_actions=["provide_authorized_html_or_media", "paste_authorized_text"])
    status = "partial" if coverage.get("limitations") else "text"
    if is_audio and sections:
        status = "partial"  # Transcription covers the specified audio window.
    if not sections:
        status = "unavailable"
        coverage.setdefault("reason", "no_readable_evidence")
    return evidence_record.create(source, status, sections, **coverage)


def read_source(options):
    source = read_social.route_url(options.url) if options.url else {"platform": "local", "kind": "file"}
    path = options.file
    if options.frame_time and not options.frame_dir:
        raise ValueError("Use --frame-dir with requested frame times.")
    if not options.frame_time and options.frame_dir:
        raise ValueError("Specify at least one --frame-time with --frame-dir.")
    if not options.url and path is None:
        raise ValueError("Provide a URL, a local file, or both.")
    if not path and (options.frame_time or options.model or options.ocr_language):
        raise ValueError("Media options require --file.")

    kind = source["kind"]
    if kind in CHATGPT | CLAUDE and (path is None or path.suffix.lower() in {".json", ".zip"}):
        return read_conversation(source, path)
    if path:
        return read_attachment(source, path, options)
    if source["platform"] == "x" and kind == "post":
        result = read_social.x_embed(source["url"])
        if result["status"] == "excerpt":
            return evidence_record.create({**source, "acquisition": result["source"]}, "partial",
                                          [{"kind": "post_excerpt", "text": result["text"]}],
                                          evidence_scope=result.get("evidence_scope", "post_excerpt"),
                                          next_actions=["open_public_post_for_full_body_or_media"])
        if result.get("http_status") in {401, 403, 429}:
            return evidence_record.create(source, "unavailable", reason=result["reason"],
                                          http_status=result["http_status"],
                                          next_actions=recovery(source, result["reason"]))
    actions = ["open_public_url_with_web_reader"]
    if source.get("embed_url") or source.get("playback_url"):
        actions.append("try_verified_public_embed_if_needed")
    actions.append("provide_authorized_html_or_media")
    return evidence_record.create(source, "needs_web", reason="requires_web_reader", next_actions=actions)


def show_index(record, offset, limit, kind):
    read_social.validate_page(offset, limit)
    sections = [section for section in record["sections"] if kind is None or section["kind"] == kind]
    end = offset + limit
    return {"source": record["source"], "status": record["status"], "coverage": record["coverage"],
            "total_sections": len(sections), "next_offset": end if end < len(sections) else None,
            "sections": [{**evidence_record.locator(section), "preview": section["text"][:120]}
                         for section in sections[offset:end]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="Read a URL or one explicitly supplied local file.")
    read.add_argument("url", nargs="?")
    read.add_argument("--file", type=Path)
    read.add_argument("--output", type=Path, help="Save the captured evidence as a new JSON file.")
    read.add_argument("--track", type=int, help="Absolute embedded subtitle stream index.")
    read.add_argument("--frame-time", action="append", type=float, default=[], help="Video time in seconds.")
    read.add_argument("--frame-dir", type=Path, help="New directory for extracted frame images.")
    read.add_argument("--ocr-language", help="Installed Tesseract language, e.g. eng or chi_tra+eng.")
    read.add_argument("--pdf-pages", type=int, default=20, help="Number of PDF pages to inspect from page one.")
    read.add_argument("--model", type=Path, help="Optional local Whisper model.")
    read.add_argument("--language", default="auto", help="Whisper language hint.")
    read.add_argument("--start", type=float, default=0, help="Audio window start in seconds.")
    read.add_argument("--duration", type=float, default=120, help="Audio window duration in seconds.")
    read.add_argument("--audio-track", type=int, default=0)
    for name in ("index", "search"):
        action = commands.add_parser(name)
        action.add_argument("record", type=Path)
        action.add_argument("--kind", help="Filter by evidence type.")
        action.add_argument("--offset", type=int, default=0)
        action.add_argument("--limit", type=int, default=20)
        if name == "search":
            action.add_argument("query")
            action.add_argument("--context", type=int, default=120, help="Characters before and after each match.")
    handoff = commands.add_parser("handoff")
    handoff.add_argument("record", type=Path)
    handoff.add_argument("--notes", required=True, type=Path, help="JSON notes with citations from search.")
    handoff.add_argument("--output", required=True, type=Path)
    handoff.add_argument("--full-text", action="store_true", help="Include the full captured text.")
    args = parser.parse_args()
    try:
        if args.command == "read":
            if args.output and args.output.exists():
                raise FileExistsError("Choose a new evidence JSON path.")
            record = read_source(args)
            result = evidence_record.describe(record)
            if args.output:
                evidence_record.save(args.output, record)
                result["path"] = str(args.output)
        else:
            record = evidence_record.load(args.record)
            if args.command == "search":
                result = evidence_record.search(record, args.query, args.context, args.offset, args.limit, args.kind)
            elif args.command == "index":
                result = show_index(record, args.offset, args.limit, args.kind)
            else:
                notes = evidence_record.load_json(args.notes, evidence_record.MAX_NOTES)
                markdown = evidence_record.handoff(record, notes, args.full_text)
                evidence_record.write_new(args.output, markdown)
                result = {"status": "saved", "path": str(args.output), "coverage": record["status"]}
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
