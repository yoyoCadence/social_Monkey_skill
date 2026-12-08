"""Read ChatGPT share documents and user-provided exports as data."""

import json
import re
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request


HOSTS = {"chatgpt.com", "www.chatgpt.com", "chat.openai.com"}
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
SHARE = re.compile(rf"/share/({UUID})/?", re.I)
CONVERSATION = re.compile(rf"(?:/g/[a-z0-9_-]+)?/c/({UUID})/?", re.I)
DOCUMENT_LIMIT = 16 * 1024 * 1024
EXPORT_LIMIT = 128 * 1024 * 1024
ROLES = ("user", "assistant")


def route_chatgpt(path, url):
    if match := SHARE.fullmatch(path):
        share_id = match[1].lower()
        return {"platform": "chatgpt", "kind": "chatgpt_share", "content_id": share_id,
                "url": f"https://chatgpt.com/share/{share_id}"}
    if match := CONVERSATION.fullmatch(path):
        return {"platform": "chatgpt", "kind": "chatgpt_conversation",
                "content_id": match[1].lower(), "url": url,
                "access": "requires_authorized_source"}
    return {"platform": "chatgpt", "kind": "page", "url": url}


class ShareDocument(HTMLParser):
    """Read the public document's transcript JSON and canonical URL."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonical = set()
        self.capture = None
        self.transcripts = []
        self.title = ""

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "link" and attributes.get("rel") == "canonical":
            self.canonical.add(attributes.get("href"))
        elif tag == "title":
            self.capture = "title"
        elif (tag == "script" and attributes.get("id") == "octane-conversation-transcript"
              and attributes.get("type") == "application/json"):
            self.transcripts.append("")
            self.capture = "script"

    def handle_endtag(self, tag):
        if tag == self.capture:
            self.capture = None

    def handle_data(self, data):
        if self.capture == "script":
            self.transcripts[-1] += data
        elif self.capture == "title":
            self.title += data


def page_messages(result, title, messages, partial, offset, limit):
    page = messages[offset:offset + limit]
    next_offset = offset + len(page)
    return {**result, "status": "partial" if partial else "transcript",
            "title": title if isinstance(title, str) else "", "messages": page,
            "total_messages": len(messages), "offset": offset,
            "next_offset": next_offset if next_offset < len(messages) else None}


def parse_share_document(raw, source, result, offset, limit):
    document = ShareDocument()
    try:
        document.feed(raw.decode("utf-8"))
        document.close()
        if not document.transcripts:
            return {**result, "reason": "no_transcript_payload"}
        if document.canonical not in ({source["url"]}, {source["url"] + "/"}):
            return {**result, "reason": "unverified_share_id"}
        if len(document.transcripts) != 1:
            return {**result, "reason": "ambiguous_transcript"}
        payload = json.loads(document.transcripts[0])
    except (UnicodeError, ValueError, RecursionError):
        return {**result, "reason": "invalid_document"}
    if not isinstance(payload, dict) or not isinstance(payload.get("rows"), list):
        return {**result, "reason": "unsupported_transcript_format"}

    messages = []
    partial = bool(payload.get("streaming"))
    for row in payload["rows"]:
        frame = row.get("frame") if isinstance(row, dict) else None
        if not isinstance(frame, dict) or frame.get("role") not in ROLES:
            partial = True
            continue
        role = frame["role"]
        message_id = frame.get("id")
        if role == "user":
            text = frame.get("text")
            partial |= bool(frame.get("attachments") or frame.get("fileAttachments"))
        else:
            answer = row.get("source")
            if not isinstance(answer, dict):
                partial = True
                continue
            if ("publicShareId" in answer and answer["publicShareId"] != source["content_id"]
                    or answer.get("messageId") != message_id):
                return {**result, "reason": "transcript_identity_mismatch"}
            text = answer.get("markdown")
            if not text and isinstance(answer.get("dil"), dict):
                text = answer["dil"].get("fallbackMarkdown")
                partial = True
            partial |= answer.get("status") not in (None, "complete") or bool(frame.get("isStreaming"))
        if not isinstance(text, str) or not text.strip() or not isinstance(message_id, str) or not message_id:
            partial = True
            continue
        messages.append({"role": role, "id": message_id, "text": text})
    if not messages:
        return {**result, "reason": "no_readable_messages"}
    return page_messages(result, document.title.strip(), messages, partial, offset, limit)


def read_share(source, opener, offset, limit):
    result = {"url": source["url"], "source": "chatgpt_public_share", "status": "unavailable",
              "evidence_scope": "shared_text", "messages": []}
    request = Request(source["url"], headers={
        "Accept": "text/html",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
    })
    try:
        with opener.open(request, timeout=15) as response:
            if response.headers.get_content_type() != "text/html":
                return {**result, "reason": "unexpected_content_type"}
            raw = response.read(DOCUMENT_LIMIT + 1)
    except HTTPError as error:
        reasons = {401: "access_restricted", 403: "access_restricted", 404: "share_unavailable",
                   410: "share_unavailable", 429: "rate_limited"}
        reason = "redirect_refused" if 300 <= error.code < 400 else reasons.get(error.code, "http_error")
        return {**result, "reason": reason, "http_status": error.code}
    except (OSError, HTTPException):
        return {**result, "reason": "network_unavailable"}
    if len(raw) > DOCUMENT_LIMIT:
        return {**result, "reason": "response_too_large"}
    return parse_share_document(raw, source, result, offset, limit)


def export_branch(conversation):
    """Follow only the exported active branch, in chronological order."""
    mapping = conversation.get("mapping")
    node_id = conversation.get("current_node")
    if not isinstance(mapping, dict) or not isinstance(node_id, str):
        raise ValueError("The selected export does not identify an active conversation branch.")
    nodes = []
    seen = set()
    while node_id is not None:
        if not isinstance(node_id, str) or node_id in seen or not isinstance(mapping.get(node_id), dict):
            raise ValueError("The selected export has an invalid active conversation branch.")
        seen.add(node_id)
        node = mapping[node_id]
        nodes.append((node_id, node.get("message")))
        if "parent" not in node:
            raise ValueError("The selected export has an invalid active conversation branch.")
        node_id = node["parent"]
    return reversed(nodes)


def read_export(source, path, offset, limit):
    with path.open("rb") as file:
        raw = file.read(EXPORT_LIMIT + 1)
    if len(raw) > EXPORT_LIMIT:
        raise ValueError("Provide the exported JSON file or selected conversation under 128 MiB.")
    try:
        payload = json.loads(raw)
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError("Provide a valid ChatGPT conversation JSON export.") from None
    entries = payload if isinstance(payload, list) else [payload]
    matches = [entry for entry in entries if isinstance(entry, dict)
               and (entry.get("conversation_id") or entry.get("id")) == source["content_id"]]
    result = {"url": source["url"], "source": "chatgpt_export", "status": "unavailable",
              "evidence_scope": "active_branch_text", "messages": []}
    if len(matches) != 1:
        return {**result, "reason": "ambiguous_export_match" if matches else "conversation_not_in_export"}

    conversation = matches[0]
    messages = []
    partial = False
    for node_id, message in export_branch(conversation):
        if not isinstance(message, dict):
            continue
        author = message.get("author")
        role = author.get("role") if isinstance(author, dict) else None
        if role not in ROLES or message.get("channel") not in (None, "final"):
            continue
        metadata = message.get("metadata")
        if isinstance(metadata, dict):
            if metadata.get("is_visually_hidden_from_conversation"):
                continue
            partial |= bool(metadata.get("attachments"))
        if message.get("recipient") not in (None, "all"):
            continue
        content = message.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list) or content.get("content_type") not in ("text", "multimodal_text"):
            partial = True
            continue
        text = "\n".join(part for part in parts if isinstance(part, str))
        partial |= any(not isinstance(part, str) for part in parts)
        if text.strip():
            messages.append({"role": role, "id": node_id, "text": text})
    if not messages:
        return {**result, "reason": "no_readable_messages"}
    return page_messages(result, conversation.get("title"), messages, partial, offset, limit)
