"""Regression cases for content selection, provenance, and caption coverage."""

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import read_social as reader


class ReaderTests(unittest.TestCase):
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
