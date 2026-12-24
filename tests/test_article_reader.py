"""Saved article HTML whose end tags were left out, as HTML allows."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import article_reader


def blocks(html, **kwargs):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "article.html"
        path.write_text(html, encoding="utf-8")
        return article_reader.read_article(path, 0, None, **kwargs)


class ImpliedEndTagTest(unittest.TestCase):
    def test_paragraphs_without_end_tags_stay_separate(self):
        self.assertEqual(blocks("<main><p>First para.<p>Second para.</main>")["blocks"], ["First para.", "Second para."])

    def test_a_block_after_an_open_paragraph_starts_a_new_block(self):
        self.assertEqual(blocks("<main><p>Intro<div>Body</div><h2>Next</h2></main>")["blocks"], ["Intro", "Body", "Next"])

    def test_list_items_without_end_tags(self):
        self.assertEqual(blocks("<main><ul><li>One<li><a href=x>Two</a></ul><p>After.</main>")["blocks"], ["One", "Two", "After."])
        self.assertEqual(blocks("<main><dl><dt>Term<dd>Meaning</dl><p>x</main>")["blocks"], ["Term", "Meaning", "x"])

    def test_nested_lists_are_not_closed_by_inner_items(self):
        self.assertEqual(blocks("<main><ul><li>Outer<ul><li>Inner</ul><li>Outer two</ul></main>")["blocks"],
                         ["Outer", "Inner", "Outer two"])

    def test_inline_text_in_a_paragraph_is_unchanged(self):
        self.assertEqual(blocks("<article><p>Hello <b>bold</b> and <i>it</i>.</p></article>")["blocks"], ["Hello bold and it."])

    def test_table_cells_keep_their_text(self):
        page = blocks("<main><p>Lead<table><tr><th>A<td>1</table></main>", include_tables=True)
        self.assertEqual(page["blocks"][0], "Lead")
        self.assertEqual([[c["text"] for c in row] for row in page["tables"][0]], [["A", "1"]])


if __name__ == "__main__":
    unittest.main()
