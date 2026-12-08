"""Read a Claude public conversation snapshot as text."""

import json
import re
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request

from chatgpt_reader import DOCUMENT_LIMIT, UUID, page_messages


HOSTS = {"claude.ai", "www.claude.ai"}
SHARE = re.compile(rf"/share/({UUID})/?", re.I)
CONVERSATION = re.compile(rf"/chat/({UUID})/?", re.I)
SPEAKERS = {"human": "user", "assistant": "assistant"}


def route_claude(path, url):
    if match := SHARE.fullmatch(path):
        share_id = match[1].lower()
        return {"platform": "claude", "kind": "claude_share", "content_id": share_id,
                "url": f"https://claude.ai/share/{share_id}"}
    if match := CONVERSATION.fullmatch(path):
        return {"platform": "claude", "kind": "claude_conversation",
                "content_id": match[1].lower(), "url": url, "access": "requires_authorized_source"}
    return {"platform": "claude", "kind": "page", "url": url}


def parse_snapshot(raw, source, result, offset, limit):
    if len(raw) > DOCUMENT_LIMIT:
        return {**result, "reason": "response_too_large"}
    try:
        payload = json.loads(raw)
    except (UnicodeError, ValueError, RecursionError):
        return {**result, "reason": "invalid_snapshot"}
    if not isinstance(payload, dict) or not isinstance(payload.get("chat_messages"), list):
        return {**result, "reason": "unsupported_snapshot_format"}
    if payload.get("uuid") != source["content_id"]:
        return {**result, "reason": "snapshot_identity_mismatch"}

    rows = payload["chat_messages"]
    if all(isinstance(row, dict) and type(row.get("index")) is int for row in rows):
        rows = sorted(rows, key=lambda row: row["index"])
    messages = []
    limitations = set()
    for row in rows:
        sender = row.get("sender") if isinstance(row, dict) else None
        if not isinstance(sender, str) or sender not in SPEAKERS:
            limitations.add("unsupported_turn")
            continue
        if row.get("attachments") or row.get("files"):
            limitations.add("attachments")
        parts = row.get("content")
        if isinstance(parts, list) and parts:
            texts = [part["text"] for part in parts if isinstance(part, dict)
                     and part.get("type") == "text" and isinstance(part.get("text"), str)]
            if len(texts) != len(parts):
                limitations.add("non_text_blocks")
        else:
            texts = [row.get("text")] if isinstance(row.get("text"), str) else []
        text = "\n\n".join(texts)
        if text.strip():
            message_id = row.get("uuid")
            messages.append({"role": SPEAKERS[sender], "text": text,
                             "id": message_id if isinstance(message_id, str) else None})
        else:
            limitations.add("unsupported_turn")
    if not messages:
        return {**result, "reason": "no_readable_messages"}
    title = payload.get("snapshot_name") or payload.get("name")
    return page_messages({**result, "limitations": sorted(limitations)}, title,
                         messages, bool(limitations), offset, limit)


def read_share(source, opener, snapshot, offset, limit):
    result = {"url": source["url"], "source": "claude_public_share", "status": "unavailable",
              "evidence_scope": "shared_text", "messages": []}
    if snapshot is not None:
        with snapshot.open("rb") as file:
            return parse_snapshot(file.read(DOCUMENT_LIMIT + 1), source,
                                  {**result, "source": "provided_claude_snapshot"}, offset, limit)

    endpoint = f"https://claude.ai/api/chat_snapshots/{source['content_id']}?rendering_mode=messages"
    request = Request(endpoint, headers={"Accept": "application/json"})
    try:
        with opener.open(request, timeout=15) as response:
            if response.headers.get_content_type() != "application/json":
                return {**result, "reason": "unexpected_content_type"}
            raw = response.read(DOCUMENT_LIMIT + 1)
    except HTTPError as error:
        reasons = {401: "access_restricted", 403: "access_restricted", 404: "share_unavailable",
                   410: "share_unavailable", 429: "rate_limited", 503: "upstream_unavailable"}
        reason = "redirect_refused" if 300 <= error.code < 400 else reasons.get(error.code, "http_error")
        if error.headers and error.headers.get("cf-mitigated") == "challenge":
            reason = "verification_required"
        elif error.code == 403 and error.fp is not None:
            body = error.read(8192).lower()
            if b"<title>just a moment" in body and b"challenge-platform" in body:
                reason = "verification_required"
        error.close()
        return {**result, "reason": reason, "http_status": error.code}
    except (OSError, HTTPException):
        return {**result, "reason": "network_unavailable"}
    return parse_snapshot(raw, source, result, offset, limit)
