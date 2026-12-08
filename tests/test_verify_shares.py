"""Test share verification outcomes independently of transient network access."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_shares as verifier


CHATGPT = "https://chatgpt.com/share/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
CLAUDE = "https://claude.ai/share/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
CLAUDE_OTHER = CLAUDE.replace("bbbbbbbb", "cccccccc")


def transcript(url, provider):
    return {"url": url, "source": provider + "_public_share", "status": "transcript",
            "evidence_scope": "shared_text", "total_messages": 2, "offset": 0, "next_offset": None,
            "title": "private test title", "messages": [
                {"role": "user", "text": "private question"},
                {"role": "assistant", "text": "private reply"},
            ]}


class VerifySharesTests(unittest.TestCase):
    def test_checks_full_text_and_expected_count_without_exposing_input(self):
        actual = transcript(CHATGPT, "chatgpt")
        with patch.object(verifier, "read_chatgpt", return_value=actual) as read:
            report = verifier.verify([("example", CHATGPT, 2)], None, True)
            self.assertEqual(report["outcome"], "passed")
            self.assertEqual(report["checks"][0]["verified_messages"], 2)
            read.assert_called_once_with(CHATGPT, None, 0, verifier.PAGE_SIZE)
        raw = json.dumps(report)
        self.assertNotIn("private", raw)
        self.assertNotIn(CHATGPT, raw)
        route = verifier.route_url(CHATGPT)
        mismatch = verifier.assess(actual, route, None, 3, True)
        self.assertEqual(mismatch["reason"], "unexpected_message_count")
        actual["total_messages"] = 3
        self.assertEqual(verifier.assess(actual, route, None, None, True)["reason"], "unexpected_pagination")

    def test_preview_wrong_identity_and_partial_are_distinct(self):
        route = verifier.route_url(CHATGPT)
        actual = transcript(CHATGPT, "chatgpt")
        self.assertEqual(verifier.assess({**actual, "messages": []}, route, None, None, False)["reason"],
                         "missing_message_text")
        self.assertEqual(verifier.assess({**actual, "url": CLAUDE}, route, None, None, False)["reason"],
                         "unexpected_source")
        partial = verifier.assess({**actual, "status": "partial"}, route, None, 2, False)
        self.assertEqual(partial["outcome"], "partial")
        self.assertEqual(partial["verified_messages"], 2)

    def test_challenge_skips_only_remaining_samples_for_that_platform(self):
        blocked = {"status": "unavailable", "reason": "verification_required", "http_status": 403}
        with patch.object(verifier, "read_claude", return_value=blocked) as claude, patch.object(
            verifier, "read_chatgpt", return_value=transcript(CHATGPT, "chatgpt")
        ):
            report = verifier.verify([("first", CLAUDE, 2), ("second", CLAUDE_OTHER, 2),
                                      ("control", CHATGPT, 2)], None, True)
            self.assertEqual(report["outcome"], "incomplete")
            self.assertEqual([check["outcome"] for check in report["checks"]], ["blocked", "skipped", "passed"])
            claude.assert_called_once()
        self.assertEqual(verifier.assess(
            {"status": "unavailable", "reason": "upstream_unavailable", "http_status": 503},
            verifier.route_url(CHATGPT), None, None, False,
        )["outcome"], "unavailable")

    def test_offline_cli_labels_snapshot_evidence_and_rejects_wrong_id(self):
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "snapshot.json"
            snapshot.write_text(json.dumps({
                "uuid": CLAUDE.split("/")[-1], "chat_messages": [
                    {"sender": "human", "text": "private example"},
                ],
            }), encoding="utf-8")
            args = [sys.executable, verifier.__file__, "--snapshot", str(snapshot), "--expected-count", "1", "--"]
            result = json.loads(subprocess.check_output([*args, CLAUDE]))
            self.assertEqual(result["mode"], "offline_snapshot")
            self.assertEqual(result["outcome"], "passed")
            self.assertNotIn("private example", json.dumps(result))
            wrong = subprocess.run([*args, CLAUDE_OTHER], capture_output=True, text=True, check=False)
            self.assertEqual(wrong.returncode, 1)
            self.assertEqual(json.loads(wrong.stdout)["checks"][0]["reason"], "snapshot_identity_mismatch")

    def test_invalid_links_are_rejected_before_any_network_request(self):
        with patch.object(verifier, "read_chatgpt") as read:
            with self.assertRaisesRegex(ValueError, "public ChatGPT or Claude"):
                verifier.verify([("control", CHATGPT, 2), ("private", CLAUDE.replace("/share/", "/chat/"), None)],
                                None, False)
            read.assert_not_called()
