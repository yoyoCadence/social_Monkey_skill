"""Verify single-fetch workflows, citations, and local media provenance."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evidence_record
import social_evidence as workflow
import verify_matrix


SHARE = "https://chatgpt.com/share/11111111-1111-4111-8111-111111111111"


def options(**changes):
    return SimpleNamespace(**{**{
        "url": None, "file": None, "frame_time": [], "frame_dir": None, "model": None,
        "ocr_language": None, "pdf_pages": 20, "track": None, "language": "auto",
        "start": 0, "duration": 120, "audio_track": 0,
    }, **changes})


class SocialEvidenceTests(unittest.TestCase):
    def test_one_capture_searches_beyond_preview_and_page_without_refetch(self):
        messages = [{"role": "assistant", "text": "context " * 50 + f"第 {i + 1} 則"} for i in range(255)]
        with patch.object(workflow.read_social.chatgpt_reader, "read_share") as reader:
            reader.side_effect = lambda route, opener, offset, limit: workflow.read_social.chatgpt_reader.page_messages(
                {"source": "chatgpt_public_share", "evidence_scope": "shared_text"},
                "Sample", messages, False, offset, limit,
            )
            captured = workflow.read_source(options(url=SHARE))
            with tempfile.TemporaryDirectory() as directory:
                file = Path(directory) / "evidence.json"
                evidence_record.save(file, captured)
                with self.assertRaises(FileExistsError):
                    evidence_record.save(file, captured)
                record = evidence_record.load(file)
                result = evidence_record.search(record, "第 255 則")
            self.assertEqual(result["total_hits"], 1)
            self.assertEqual(result["hits"][0]["message_number"], 255)
            self.assertGreater(result["hits"][0]["match_span"][0], 120)
            self.assertEqual(len(record["sections"]), 255)
            reader.assert_called_once()
            self.assertEqual(reader.call_args.args[-2:], (0, None))

    def test_handoff_uses_exact_citations_and_safe_source_text(self):
        record = evidence_record.create({"url": SHARE}, "partial", [
            {"kind": "message", "text": "規則 HEADING```\n<script>unsafe</script>", "message_number": 4,
             "role": "assistant"},
        ], limitations=["attachments"])
        hit = evidence_record.search(record, "HEADING", context=3)["hits"][0]
        notes = {"decisions": [{"text": "照已確認規則", "citations": [hit["citation"]]}],
                 "open_items": [{"text": "核對附件", "citations": [hit["citation"]]}]}
        md = evidence_record.handoff(record, notes)
        self.assertIn("## 已決事項", md)
        self.assertIn("## 未完成項目", md)
        self.assertIn("訊息 4", md)
        self.assertIn(hit["excerpt"], md)
        self.assertIn(SHARE, md)
        self.assertIn("原對話包含未擷取的附件", md)
        self.assertIn("attachments", md)
        self.assertNotIn("<script>unsafe</script>", md)
        self.assertEqual(md.count("### Evidence 1"), 1)
        complete = evidence_record.handoff(record, notes, full_text=True)
        self.assertIn("````text", complete)
        notes["decisions"][0]["citations"][0]["id"] = "s999"
        with self.assertRaisesRegex(ValueError, "outside the captured evidence"):
            evidence_record.handoff(record, notes)

    def test_unified_routing_preserves_errors_and_does_not_fake_web_content(self):
        result = workflow.read_source(options(url="https://www.facebook.com/reel/1665351285019129/"))
        self.assertEqual(result["status"], "needs_web")
        self.assertEqual(result["sections"], [])
        self.assertIn("try_verified_public_embed_if_needed", result["coverage"]["next_actions"])
        with patch.object(workflow.read_social, "read_chatgpt", return_value={
            "status": "unavailable", "messages": [], "http_status": 503, "reason": "upstream_unavailable",
        }):
            failed = workflow.read_source(options(url=SHARE))
        self.assertEqual(failed["coverage"]["http_status"], 503)
        self.assertIn("share_selected_reply", failed["coverage"]["next_actions"])
        self.assertEqual(failed["sections"], [])

    def test_html_tables_and_caption_time_share_the_same_record_format(self):
        with tempfile.TemporaryDirectory() as directory:
            html = Path(directory) / "article.html"
            html.write_text("<nav><table><tr><td>hidden</td></tr></table></nav>"
                            "<article><h1>量測</h1><table><tr><th colspan='2'>壓力</th></tr>"
                            "<tr><td>10</td><td>MPa</td></tr></table></article>", encoding="utf-8")
            record = workflow.read_source(options(file=html))
            table = next(section for section in record["sections"] if section["kind"] == "html_table")
            self.assertEqual(table["rows"][0], [{"header": True, "colspan": 2, "text": "壓力"}])
            self.assertEqual(table["text"], "壓力\n10 | MPa")
            self.assertNotIn("hidden", json.dumps(record))
            captions = Path(directory) / "captions.srt"
            captions.write_text("1\n00:00:00,500 --> 00:00:01,500\n開始\n", encoding="utf-8")
            record = workflow.read_source(options(file=captions))
            self.assertEqual(record["sections"][0]["origin"], "provided_subtitle_file")
            self.assertEqual(record["sections"][0]["start_ms"], 500)
            self.assertEqual(record["sections"][0]["end_ms"], 1500)

    def test_audio_machine_segments_are_labelled_and_time_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "audio.wav"
            file.touch()
            with patch.object(workflow.media_evidence, "transcribe_media", return_value={
                "status": "transcript", "audio_start_ms": 3000, "audio_end_ms": 4500,
                "segments": [{"start_ms": 3100, "end_ms": 4300, "text": "口白"}],
            }):
                result = workflow.read_source(options(file=file, model=Path("model.bin"), start=3))
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["coverage"]["audio_range_ms"], [3000, 4500])
            self.assertEqual(result["sections"][0]["origin"], "machine_transcription")
            self.assertEqual(result["sections"][0]["start_ms"], 3100)

    def test_ocr_supports_searchable_contiguous_chinese(self):
        tsv = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
               "5\t1\t1\t1\t1\t1\t2\t3\t10\t10\t96\t壓力\n"
               "5\t1\t1\t1\t1\t2\t14\t3\t10\t10\t94\t測試\n")
        with patch.object(workflow.media_evidence, "run_bytes", return_value=SimpleNamespace(stdout=tsv.encode())) as run:
            sections = workflow.media_evidence.ocr_lines(b"image", "chi_tra+eng")
        self.assertIn("tessedit_create_tsv=1", run.call_args.args[0])
        self.assertEqual(sections[0]["box"], [2, 3, 24, 13])
        self.assertEqual(sections[0]["confidence"], 95)
        record = evidence_record.create({}, "partial", sections)
        self.assertEqual(evidence_record.search(record, "壓力測試")["total_hits"], 1)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools required")
    def test_frame_evidence_reports_observed_not_requested_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            video = folder / "video.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=5:d=2",
                            "-threads", "1", "-c:v", "mpeg4", str(video)], check=True, timeout=15)
            frames = folder / "frames"
            result = workflow.read_source(options(file=video, frame_time=[.75], frame_dir=frames))
            self.assertEqual(result["sections"][0]["requested_ms"], 750)
            self.assertEqual(result["sections"][0]["start_ms"], 800)
            self.assertTrue((frames / result["sections"][0]["asset"]).is_file())

    def test_matrix_counts_route_and_content_evidence_independently(self):
        cases = evidence_record.load_json(verify_matrix.CASES, 65536)
        routes = verify_matrix.check_routes(cases)
        self.assertTrue(all(case["outcome"] == "passed" and case["mode"] == "route_only" for case in routes))
        evidence = evidence_record.create({"platform": "local"}, "partial", [
            {"kind": "speech", "text": "test"}, {"kind": "frame", "asset": "frame.png", "text": ""},
        ])
        report = verify_matrix.check_record("demo", evidence)
        self.assertEqual(report["mode"], "saved_evidence")
        self.assertEqual(report["outcome"], "partial")
        self.assertEqual(report["evidence_counts"], {"speech": 1, "frame": 1})
        self.assertNotIn("test", json.dumps(report))
