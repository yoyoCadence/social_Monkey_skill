"""Local-file reads, argument checks, routing without a fetch, and the CLI round trip of social_evidence.py."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import social_evidence as workflow


def options(**changes):
    return SimpleNamespace(**{**{
        "url": None, "file": None, "frame_time": [], "frame_dir": None, "model": None,
        "ocr_language": None, "pdf_pages": 20, "track": None, "language": "auto",
        "start": 0, "duration": 120, "audio_track": 0,
    }, **changes})


class LocalFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def file(self, name, data):
        path = self.dir / name
        path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
        return path

    def test_text_is_split_into_paragraph_sections(self):
        path = self.file("notes.md", "\ufeff第一段\n第二行\n\n  \n第二段\n\n\n第三段")
        record = workflow.read_source(options(file=path))
        self.assertEqual(record["status"], "text")
        self.assertEqual([s["text"] for s in record["sections"]], ["第一段\n第二行", "第二段", "第三段"])
        self.assertEqual([s["id"] for s in record["sections"]], ["s1", "s2", "s3"])
        self.assertEqual(record["source"]["acquisition"], "provided_file")
        self.assertEqual(record["source"]["file"], "notes.md")

    def test_empty_text_is_unavailable_not_an_empty_success(self):
        record = workflow.read_source(options(file=self.file("blank.txt", "\n \n\t\n")))
        self.assertEqual(record["status"], "unavailable")
        self.assertEqual(record["coverage"]["reason"], "no_readable_evidence")
        self.assertEqual(record["sections"], [])

    def test_unsupported_file_type_offers_next_actions(self):
        record = workflow.read_source(options(file=self.file("data.xlsx", b"PK\x03\x04")))
        self.assertEqual(record["status"], "unavailable")
        self.assertEqual(record["coverage"]["reason"], "unsupported_file_type")
        self.assertIn("paste_authorized_text", record["coverage"]["next_actions"])

    def test_option_mistakes_are_refused_before_reading(self):
        text = self.file("a.txt", "x")
        cases = [
            (options(file=self.dir / "missing.txt"), "existing local file"),
            (options(), "URL, a local file"),
            (options(file=text, frame_time=[1.0]), "--frame-dir"),
            (options(file=text, frame_dir=self.dir / "frames"), "--frame-time"),
            (options(file=text, frame_time=[1.0], frame_dir=self.dir / "frames"), "requires a local video"),
            (options(file=text, model=self.dir / "m.bin"), "video or audio"),
            (options(url="https://example.com/a", ocr_language="eng"), "require --file"),
        ]
        for opts, message in cases:
            with self.assertRaises(ValueError) as caught:
                workflow.read_source(opts)
            self.assertIn(message, str(caught.exception))

    def test_index_pages_through_sections_with_short_previews(self):
        path = self.file("long.txt", "\n\n".join(f"段落 {i} " + "字" * 200 for i in range(1, 6)))
        record = workflow.read_source(options(file=path))
        first = workflow.show_index(record, 0, 2, None)
        self.assertEqual(first["total_sections"], 5)
        self.assertEqual(first["next_offset"], 2)
        self.assertEqual(len(first["sections"]), 2)
        self.assertEqual(len(first["sections"][0]["preview"]), 120)
        last = workflow.show_index(record, 4, 2, None)
        self.assertIsNone(last["next_offset"])
        self.assertEqual(workflow.show_index(record, 0, 20, "message")["total_sections"], 0)


class RoutingTests(unittest.TestCase):
    def test_a_web_page_is_handed_to_a_web_reader_not_faked(self):
        record = workflow.read_source(options(url="https://example.com/a"))
        self.assertEqual(record["status"], "needs_web")
        self.assertEqual(record["sections"], [])
        self.assertEqual(record["coverage"]["next_actions"][0], "open_public_url_with_web_reader")

    def test_an_x_post_excerpt_is_partial_and_a_blocked_one_is_unavailable(self):
        url = "https://x.com/someone/status/1234567890"
        with patch.object(workflow.read_social, "x_embed", return_value={
            "status": "excerpt", "source": "x_publish", "text": "hello from the post"}):
            record = workflow.read_source(options(url=url))
        self.assertEqual(record["status"], "partial")
        self.assertEqual(record["sections"][0]["text"], "hello from the post")
        self.assertEqual(record["coverage"]["evidence_scope"], "post_excerpt")
        with patch.object(workflow.read_social, "x_embed", return_value={
            "status": "unavailable", "reason": "upstream_unavailable", "http_status": 403}):
            blocked = workflow.read_source(options(url=url))
        self.assertEqual(blocked["status"], "unavailable")
        self.assertEqual(blocked["coverage"]["http_status"], 403)
        self.assertEqual(blocked["coverage"]["next_actions"], ["provide_authorized_html_or_media", "paste_authorized_text"])

    def test_recovery_actions_follow_the_platform(self):
        self.assertEqual(workflow.recovery({"kind": "chatgpt_share", "platform": "chatgpt"}, "upstream_unavailable"),
                         ["share_selected_reply", "provide_selected_export"])
        self.assertEqual(workflow.recovery({"kind": "chatgpt_share", "platform": "chatgpt"}, "not_found")[0],
                         "provide_selected_export")
        self.assertEqual(workflow.recovery({"kind": "claude_share", "platform": "claude"}, None)[0],
                         "provide_matching_snapshot")


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "social_evidence.py"), *map(str, args)],
                              capture_output=True, text=True)

    def test_read_save_index_and_search_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / "meeting.txt"
            source.write_text("議程\n\n決定：週五上線\n\n待辦：補測試", encoding="utf-8")
            evidence = folder / "evidence.json"
            read = self.run_cli("read", "--file", source, "--output", evidence)
            self.assertEqual(read.returncode, 0, read.stderr)
            self.assertEqual(json.loads(read.stdout)["path"], str(evidence))
            again = self.run_cli("read", "--file", source, "--output", evidence)
            self.assertEqual(again.returncode, 2)                 # never overwrites saved evidence
            self.assertIn("new evidence JSON path", again.stderr)
            index = json.loads(self.run_cli("index", evidence).stdout)
            self.assertEqual(index["total_sections"], 3)
            search = json.loads(self.run_cli("search", evidence, "週五").stdout)
            self.assertEqual(search["total_hits"], 1)
            broken = folder / "broken.json"
            broken.write_text("{", encoding="utf-8")
            bad = self.run_cli("index", broken)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("valid local JSON", bad.stderr)


if __name__ == "__main__":
    unittest.main()
