"""Routing, saved-evidence and exit-code checks of verify_matrix.py, with no network."""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import verify_matrix


def record(status="text", sections=()):
    return {"version": 1, "source": {"platform": "facebook"}, "coverage": {},
            "status": status, "sections": list(sections)}


def run_main(*argv):
    out = io.StringIO()
    with patch.object(sys, "argv", ["verify_matrix.py", *argv]), redirect_stdout(out):
        code = verify_matrix.main()
    return code, json.loads(out.getvalue())


class RouteTests(unittest.TestCase):
    def test_bundled_cases_all_route_as_expected(self):
        cases = json.loads(verify_matrix.CASES.read_text(encoding="utf-8"))
        checks = verify_matrix.check_routes(cases)
        self.assertEqual(len(checks), len(cases))
        self.assertEqual({c["outcome"] for c in checks}, {"passed"})

    def test_mismatched_fields_are_named(self):
        url = "https://www.facebook.com/example/posts/123456"
        checks = verify_matrix.check_routes([
            ("wrong-id", url, {"platform": "facebook", "kind": "post", "content_id": "999"})])
        self.assertEqual(checks[0]["outcome"], "failed")
        self.assertEqual(checks[0]["mismatched_fields"], ["content_id"])
        self.assertEqual(checks[0]["mode"], "route_only")


class RecordTests(unittest.TestCase):
    def test_text_record_passes_and_counts_kinds(self):
        check = verify_matrix.check_record("r", record(sections=[
            {"id": "s1", "kind": "post_text", "text": "hello"},
            {"id": "s2", "kind": "post_text", "text": "world"}]))
        self.assertEqual(check["outcome"], "passed")
        self.assertEqual(check["evidence_counts"], {"post_text": 2})
        self.assertEqual(check["platform"], "facebook")

    def test_non_text_status_is_partial(self):
        check = verify_matrix.check_record("r", record(status="partial", sections=[
            {"id": "s1", "kind": "caption", "text": "line"}]))
        self.assertEqual(check["outcome"], "partial")

    def test_blank_sections_count_as_unavailable(self):
        check = verify_matrix.check_record("r", record(sections=[
            {"id": "s1", "kind": "post_text", "text": "   "},
            {"id": "s2", "kind": "frame", "text": ""}]))
        self.assertEqual(check["outcome"], "unavailable")
        self.assertEqual(check["evidence_counts"], {})

    def test_frame_with_asset_counts_without_text(self):
        check = verify_matrix.check_record("r", record(sections=[
            {"id": "s1", "kind": "frame", "text": "", "asset": "frame-1.png"}]))
        self.assertEqual(check["evidence_counts"], {"frame": 1})


class MainTests(unittest.TestCase):
    def test_routes_only_exit_zero(self):
        code, report = run_main()
        self.assertEqual(code, 0)
        self.assertEqual(report["live"], [])
        self.assertEqual(report["saved_evidence"], [])

    def test_failed_route_exits_one(self):
        bad = {"case": "x", "platform": "facebook", "mode": "route_only",
               "outcome": "failed", "mismatched_fields": ["kind"]}
        with patch.object(verify_matrix, "check_routes", return_value=[bad]):
            code, _ = run_main()
        self.assertEqual(code, 1)

    def test_partial_record_exits_two(self):
        with patch.object(verify_matrix.evidence_record, "load",
                          return_value=record(status="partial", sections=[
                              {"id": "s1", "kind": "caption", "text": "line"}])):
            code, report = run_main("--record", "saved.json")
        self.assertEqual(code, 2)
        self.assertEqual(report["saved_evidence"][0]["case"], "record-1")

    def test_live_runs_only_the_chosen_platform(self):
        seen = {}

        def fake_verify(controls, _session, require_both_roles):
            seen["names"] = [case[0] for case in controls]
            seen["both"] = require_both_roles
            return {"checks": [{"case": controls[0][0], "outcome": "passed"}]}

        with patch.object(verify_matrix, "verify", side_effect=fake_verify):
            code, report = run_main("--live", "claude")
        self.assertEqual(code, 0)
        self.assertTrue(seen["names"])
        self.assertTrue(all(name.startswith("claude") for name in seen["names"]))
        self.assertTrue(seen["both"])
        self.assertEqual(report["live"][0]["mode"], "live_guest")

    def test_bad_record_is_a_usage_error(self):
        with patch.object(sys, "argv", ["verify_matrix.py", "--record", "/nonexistent/x.json"]), \
                redirect_stdout(io.StringIO()), patch("sys.stderr", io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                verify_matrix.main()
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
