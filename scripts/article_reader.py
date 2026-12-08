"""Extract article text from a user-provided UTF-8 HTML document."""

import re
from html.parser import HTMLParser


IGNORED = {"aside", "button", "footer", "form", "head", "iframe", "nav", "noscript",
           "script", "style", "svg", "template"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}
BLOCK = {"blockquote", "br", "dd", "div", "dt", "h1", "h2", "h3", "h4", "h5", "h6",
         "hr", "li", "p", "pre", "section", "table", "td", "th", "tr"}
MAX_HTML = 8 * 1024 * 1024


class ArticleDocument(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.regions = {"article": [], "main": []}
        self.title = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        role = attrs.get("role")
        ignored = ((bool(self.stack) and self.stack[-1][1]) or tag in IGNORED
                   or "hidden" in attrs or attrs.get("aria-hidden") == "true"
                   or role in ("navigation", "complementary", "contentinfo", "dialog"))
        region = None
        landmark = tag if tag in self.regions else role
        if not ignored and landmark in self.regions:
            region = []
            self.regions[landmark].append(region)
        if not ignored and tag in BLOCK:
            self.handle_data("\n")
        if tag not in VOID:
            self.stack.append((tag, ignored, region))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            frame = self.stack[i]
            if frame[0] == tag:
                if not frame[1] and tag in BLOCK:
                    self.handle_data("\n")
                del self.stack[i:]
                return

    def handle_data(self, text):
        if not self.stack:
            return
        if self.stack[-1][0] == "title":
            self.title.append(text)
        if self.stack[-1][1]:
            return
        preformatted = any(frame[0] == "pre" for frame in self.stack)
        if not preformatted and text != "\n":
            text = re.sub(r"\s+", " ", text)
        for _, _, region in self.stack:
            if region is not None:
                if not preformatted and text == " " and (not region or region[-1].endswith("\n")):
                    continue
                region.append(text)


def read_article(path, offset, limit):
    with path.open("rb") as file:
        raw = file.read(MAX_HTML + 1)
    if len(raw) > MAX_HTML:
        raise ValueError("Provide an HTML file under 8 MiB.")
    try:
        parser = ArticleDocument()
        parser.feed(raw.decode("utf-8-sig"))
        parser.close()
    except (UnicodeError, ValueError):
        raise ValueError("Provide a UTF-8 HTML document.") from None
    result = {"source": "provided_html", "status": "unavailable", "evidence_scope": "article_text",
              "title": "".join(parser.title).strip(), "blocks": []}
    for candidates in parser.regions.values():
        readable = ["".join(parts) for parts in candidates if "".join(parts).strip()]
        if len(readable) > 1:
            return {**result, "reason": "multiple_content_regions"}
        if readable:
            blocks = [block.strip("\n") for block in re.split(r"\n[ \t]*\n", readable[0]) if block.strip()]
            next_offset = offset + limit
            return {**result, "status": "text", "blocks": blocks[offset:next_offset],
                    "total_blocks": len(blocks), "offset": offset,
                    "next_offset": next_offset if next_offset < len(blocks) else None}
    return {**result, "reason": "no_main_text"}
