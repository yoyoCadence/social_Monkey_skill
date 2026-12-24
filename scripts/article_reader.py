"""Extract article text from a user-provided UTF-8 HTML document."""

import re
from html.parser import HTMLParser


IGNORED = {"aside", "button", "footer", "form", "head", "iframe", "nav", "noscript",
           "script", "style", "svg", "template"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}
BLOCK = {"blockquote", "br", "dd", "div", "dl", "dt", "h1", "h2", "h3", "h4", "h5", "h6",
         "hr", "li", "menu", "ol", "p", "pre", "section", "table", "td", "th", "tr", "ul"}
MAX_HTML = 8 * 1024 * 1024
# Start tags that end an open <p> (HTML lets </p> be left out before them), as browsers parse it.
P_CLOSERS = {"address", "article", "aside", "blockquote", "details", "div", "dl", "fieldset", "figcaption",
             "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "main", "menu",
             "nav", "ol", "p", "pre", "section", "table", "ul"}


class ArticleDocument(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.regions = {"article": [], "main": []}
        self.tables = []
        self.title = []

    def handle_starttag(self, tag, attrs):
        self.close_implied(tag)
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
            table_part = self.start_table_part(tag, attrs) if not ignored else None
            self.stack.append((tag, ignored, region, table_part))

    def close_implied(self, tag):
        """End a <p> or list item whose end tag was left out, so paragraphs stay separate blocks."""
        if tag in P_CLOSERS and self.stack and self.stack[-1][0] == "p":
            self.handle_endtag("p")
        if tag in ("li", "dt", "dd"):
            same = {"li"} if tag == "li" else {"dt", "dd"}
            for frame in reversed(self.stack):
                if frame[0] in ("ul", "ol", "dl", "menu", "table"):
                    break
                if frame[0] in same:
                    self.handle_endtag(frame[0])
                    break

    def start_table_part(self, tag, attrs):
        if tag == "table":
            regions = {id(frame[2]) for frame in self.stack if frame[2] is not None}
            if regions:
                rows = []
                self.tables.append((regions, rows))
                return rows
        if tag in {"tr", "td", "th"}:
            parents = {"tr": {"table"}, "td": {"tr", "table"}, "th": {"tr", "table"}}
            for ancestor, _, _, part in reversed(self.stack):
                if ancestor in parents[tag]:
                    if part is None or (tag != "tr" and ancestor == "table"):
                        break
                    child = [] if tag == "tr" else {
                        "header": tag == "th", "parts": [],
                        **{key: int(attrs[key]) for key in ("colspan", "rowspan")
                           if re.fullmatch(r"[0-9]{1,4}", attrs.get(key) or "")},
                    }
                    part.append(child)
                    return child
        return None

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            frame = self.stack[i]
            if frame[0] == tag:
                # also when the closed element only holds blocks whose end tags were left out (<ul><li>…</ul>)
                if any(not f[1] and f[0] in BLOCK for f in self.stack[i:]):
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
        for _, _, region, _ in self.stack:
            if region is not None:
                if not preformatted and text == " " and (not region or region[-1].endswith("\n")):
                    continue
                region.append(text)
        for ancestor, _, _, part in reversed(self.stack):
            if ancestor == "table":
                break
            if ancestor in {"th", "td"} and part is not None:
                part["parts"].append(text)
                break


def read_article(path, offset, limit, include_tables=False):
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
        readable = [(id(parts), "".join(parts)) for parts in candidates if "".join(parts).strip()]
        if len(readable) > 1:
            return {**result, "reason": "multiple_content_regions"}
        if readable:
            region_id, content = readable[0]
            blocks = [block.strip("\n") for block in re.split(r"\n[ \t]*\n", content) if block.strip()]
            end = None if limit is None else offset + limit
            result.update(status="text", blocks=blocks[offset:end], total_blocks=len(blocks), offset=offset,
                          next_offset=end if end is not None and end < len(blocks) else None)
            if include_tables:
                tables = [rows for regions, rows in parser.tables if region_id in regions and any(rows)]
                result["tables"] = [
                    [[{**{key: value for key, value in cell.items() if key != "parts"},
                        "text": " ".join("".join(cell["parts"]).split())} for cell in row] for row in rows if row]
                    for rows in tables
                ]
            return result
    return {**result, "reason": "no_main_text"}
