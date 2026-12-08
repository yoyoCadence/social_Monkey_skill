"""Save, search, and cite evidence from one captured source."""

import json
import os
import re
from collections import Counter
from html import escape
from urllib.parse import quote, urlsplit


MAX_RECORD = 64 * 1024 * 1024
MAX_NOTES = 512 * 1024
SECTION_ID = re.compile(r"[a-z][a-z0-9_-]{0,39}")


def create(source, status, sections=(), **coverage):
    numbered = [{**section, "id": f"s{i}"} for i, section in enumerate(sections, 1)]
    return {"version": 1, "source": source, "status": status, "coverage": coverage, "sections": numbered}


def load_json(path, size_limit):
    with path.open("rb") as file:
        raw = file.read(size_limit + 1)
    if len(raw) > size_limit:
        raise ValueError("The local JSON exceeds the size limit.")
    try:
        return json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("Provide valid local JSON.") from None


def load(path):
    record = load_json(path, MAX_RECORD)
    if (not isinstance(record, dict) or record.get("version") != 1
            or not isinstance(record.get("source"), dict) or not isinstance(record.get("coverage"), dict)
            or not isinstance(record.get("status"), str) or not isinstance(record.get("sections"), list)):
        raise ValueError("Provide a version 1 evidence record.")
    ids = set()
    for section in record["sections"]:
        if not isinstance(section, dict):
            raise ValueError("Invalid evidence section.")
        section_id = section.get("id")
        if not isinstance(section_id, str) or not SECTION_ID.fullmatch(section_id) or section_id in ids:
            raise ValueError("Invalid or duplicated evidence section ID.")
        if not isinstance(section.get("text"), str) or not isinstance(section.get("kind"), str):
            raise ValueError("Invalid evidence section text or kind.")
        ids.add(section_id)
    return record


def write_new(path, text):
    if len(text.encode("utf-8")) > MAX_RECORD:
        raise ValueError("The output exceeds 64 MiB. Select a smaller source or export.")
    file = open(path, "x", encoding="utf-8", newline="\n", opener=lambda name, flags: os.open(name, flags, 0o600))
    try:
        with file:
            file.write(text)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def save(path, record):
    write_new(path, json.dumps(record, ensure_ascii=False, indent=2) + "\n")


def describe(record):
    sections = record["sections"]
    return {**{key: record[key] for key in ("status", "source", "coverage")},
            "section_count": len(sections),
            "sections_by_kind": dict(Counter(section["kind"] for section in sections)),
            "previews": [{**locator(section), "text": section["text"][:120]} for section in sections[:5]]}


def locator(section):
    keys = ("id", "kind", "role", "message_number", "page", "start_ms", "end_ms", "requested_ms", "asset", "origin")
    return {key: section[key] for key in keys if key in section}


def search(record, query, context=120, offset=0, limit=20, kind=None):
    if not query.strip() or len(query) > 250 or not 0 <= context <= 600 or offset < 0 or not 1 <= limit <= 100:
        raise ValueError("Use a nonempty query up to 250 characters, context 0–600, and limit 1–100.")
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    hits = []
    total = 0
    for section in record["sections"]:
        if kind is not None and section["kind"] != kind:
            continue
        text = section["text"]
        for match in pattern.finditer(text):
            if offset <= total < offset + limit:
                start, end = max(0, match.start() - context), min(len(text), match.end() + context)
                hits.append({**locator(section), "excerpt": text[start:end],
                             "match_span": [match.start(), match.end()],
                             "citation": {"id": section["id"], "start": start, "end": end}})
            total += 1
    next_offset = offset + len(hits)
    return {"source": record["source"], "status": record["status"], "coverage": record["coverage"],
            "hits": hits, "total_hits": total, "next_offset": next_offset if next_offset < total else None}


def plain(value):
    return re.sub(r"[\r\n]+", " ", escape(str(value))).replace("[", "&#91;").replace("]", "&#93;")


def fenced(text):
    size = max((len(run) for run in re.findall(r"`+", text)), default=2) + 1
    fence = "`" * max(3, size)
    return f"{fence}text\n{text}\n{fence}"


def clock(milliseconds):
    seconds, fraction = divmod(milliseconds, 1000)
    minute, second = divmod(seconds, 60)
    return f"{minute:02}:{second:02}.{fraction:03}"


def section_label(section):
    if "message_number" in section:
        role = {"user": "使用者", "assistant": "助理"}.get(section.get("role"), "")
        return f"訊息 {plain(section['message_number'])} ({role})"
    kind = {"caption": "字幕", "speech": "機器轉錄", "frame": "影格",
            "frame_ocr": "影格文字辨識", "image_ocr": "圖片文字辨識",
            "pdf_text": "PDF 文字", "html_table": "網頁表格", "article_text": "文章文字",
            "post_excerpt": "貼文摘錄", "provided_text": "提供的文字"}.get(section["kind"], section["kind"])
    if type(section.get("start_ms")) is int:
        time = clock(section["start_ms"])
        if type(section.get("end_ms")) is int:
            time += "–" + clock(section["end_ms"])
        return f"{plain(kind)} {time}"
    if "page" in section:
        return f"{plain(kind)} 第 {plain(section['page'])} 頁"
    return plain(kind)


LIMIT_LABELS = {
    "attachments": "原對話包含未擷取的附件",
    "unsupported_turn": "部分訊息格式無法解析",
    "non_text_blocks": "部分非文字內容無法解析",
    "fallback_markdown": "部分回覆來自網站提供的備用文字",
    "incomplete_turn": "部分訊息內容不完整",
    "share_streaming": "分享資料顯示回覆仍在產生",
    "visual_sample_only": "影像僅涵蓋抽取的影格",
    "no_visual_samples": "未抽取影格",
    "no_subtitle_streams": "未發現內嵌字幕",
    "speech_not_transcribed": "未轉錄音軌",
    "ocr_text_only": "圖片證據涵蓋辨識出的文字",
    "pdf_page_limit": "PDF 讀取達到指定頁數",
    "pdf_pages_without_extractable_text": "部分 PDF 頁面沒有可直接擷取的文字",
}


def handoff(record, notes, full_text=False):
    by_id = {section["id"]: section for section in record["sections"]}
    if not by_id:
        raise ValueError("Capture readable evidence before creating a handoff.")
    if not isinstance(notes, dict) or set(notes) - {"decisions", "open_items"}:
        raise ValueError("Notes must contain decisions and/or open_items.")

    source = record["source"]
    heading = plain(source.get("title") or "來源交接")
    status = {"text": "文字已擷取", "partial": "部分讀取"}.get(record["status"], record["status"])
    output = [f"# {heading}", f"讀取範圍 {plain(status)} · {len(by_id)} 筆證據"]
    if source.get("url"):
        url = str(source["url"])
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
            raise ValueError("The evidence source URL is invalid.")
        href = quote(url, safe=":/?#[]@!$&*+,;=%")
        output.append(f"[原始來源](<{href}>)")
    if source.get("file"):
        output.append("來源檔案 " + plain(source["file"]))
    coverage = record["coverage"]
    if coverage:
        limitations = coverage.get("limitations", [])
        labels = "\n".join(f"- {plain(LIMIT_LABELS.get(str(item), item))}" for item in limitations)
        if labels:
            output.append("## 讀取限制\n\n" + labels)
        output.append("讀取詳細資料\n\n" + fenced(json.dumps(coverage, ensure_ascii=False, indent=2)))

    excerpts = {}
    for key, title in (("decisions", "已決事項"), ("open_items", "未完成項目")):
        entries = notes.get(key, [])
        if not isinstance(entries, list) or len(entries) > 100:
            raise ValueError(f"Provide at most 100 entries for {key}.")
        lines = [f"## {title}"]
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("text"), str) or not entry["text"].strip():
                raise ValueError("Each note needs nonempty text.")
            citations = entry.get("citations")
            if not isinstance(citations, list) or not 1 <= len(citations) <= 10:
                raise ValueError("Each note needs 1–10 source citations.")
            links = []
            for citation in citations:
                if not isinstance(citation, dict) or not isinstance(citation.get("id"), str):
                    raise ValueError("Use citation objects from search results.")
                section = by_id.get(citation["id"])
                start, end = citation.get("start"), citation.get("end")
                if (section is None or type(start) is not int or type(end) is not int
                        or not 0 <= start < end <= len(section["text"]) or end - start > 1600):
                    raise ValueError("A citation points outside the captured evidence.")
                reference = (section["id"], start, end)
                number = excerpts.setdefault(reference, len(excerpts) + 1)
                links.append(f"[{section_label(section)}](#evidence-{number})")
            lines.append(f"- {plain(entry['text'])} ({', '.join(links)})")
        if not entries:
            lines.append("未填寫。")
        output.append("\n\n".join(lines))
    if excerpts:
        output.append("## 原文證據")
    for (section_id, start, end), number in excerpts.items():
        section = by_id[section_id]
        output.append(f"### Evidence {number}\n\n{section_label(section)} · {section_id}\n\n"
                      + fenced(section["text"][start:end]))
    if full_text:
        output.append("## 已擷取的完整內容")
        for section in record["sections"]:
            output.append(f"### {section['id']} · {section_label(section)}\n\n" + fenced(section["text"]))
    return "\n\n".join(output) + "\n"
