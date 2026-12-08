"""Regression tests for Claude shares and saved article text."""

import io
import json
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import read_social as reader


SHARE_ID = "b1111111-1111-4111-8111-111111111111"
SHARE_URL = "https://claude.ai/share/" + SHARE_ID


class WideLinkTests(unittest.TestCase):
    def test_claude_guest_reads_ordered_visible_text_without_credentials(self):
        snapshot = {"uuid": SHARE_ID, "snapshot_name": "公開測試", "chat_messages": [
            {"index": 1, "uuid": "a", "sender": "assistant", "content": [
                {"type": "thinking", "text": "hidden reasoning"},
                {"type": "text", "text": "答案"},
                {"type": "tool_use", "text": "hidden tool"},
            ]},
            {"index": 0, "uuid": "u", "sender": "human", "text": "問題"},
        ]}
        with patch.object(reader, "build_opener") as build:
            response = MagicMock()
            response.headers = Message()
            response.headers["Content-Type"] = "application/json"
            response.read.return_value = json.dumps(snapshot).encode()
            opener = build.return_value
            opener.open.return_value.__enter__.return_value = response
            result = reader.read_claude(SHARE_URL + "?utm_source=test", None, 0, 2)
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["limitations"], ["non_text_blocks"])
            self.assertEqual([(m["role"], m["text"]) for m in result["messages"]],
                             [("user", "問題"), ("assistant", "答案")])
            opener.open.assert_called_once()
            request = opener.open.call_args.args[0]
            self.assertTrue(request.full_url.startswith("https://claude.ai/api/chat_snapshots/" + SHARE_ID + "?"))
            self.assertNotIn("hidden", json.dumps(result))
            self.assertIsNone(request.get_header("Cookie"))
            self.assertIsNone(request.get_header("Authorization"))
            self.assertIsInstance(build.call_args.args[0], reader.NoRedirect)

    def test_claude_challenge_stops_and_private_links_remain_local(self):
        with patch.object(reader, "build_opener") as build:
            private_url = "https://claude.ai/chat/" + SHARE_ID
            self.assertEqual(reader.route_url(private_url)["kind"], "claude_conversation")
            self.assertEqual(reader.read_claude(private_url, None, 0, 20)["reason"], "requires_authorized_source")
            build.assert_not_called()
            request = build.return_value.open
            request.side_effect = HTTPError(SHARE_URL, 403, "Forbidden", {}, io.BytesIO(
                b"<title>Just a moment...</title><script src='/cdn-cgi/challenge-platform/x'></script>"
            ))
            self.assertEqual(reader.read_claude(SHARE_URL, None, 0, 20)["reason"], "verification_required")
            request.assert_called_once()

    def test_claude_local_snapshot_requires_matching_identity(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(reader, "build_opener") as build:
            snapshot = Path(directory) / "snapshot.json"
            snapshot.write_text(json.dumps({"uuid": "unrelated", "chat_messages": []}))
            result = reader.read_claude(SHARE_URL, snapshot, 0, 20)
            self.assertEqual(result["reason"], "snapshot_identity_mismatch")
            build.assert_not_called()

    def test_article_reads_one_region_and_excludes_navigation_and_hidden_text(self):
        html = """<html><head><title>Sample &amp; Test</title></head><body>
          <nav>Menu text</nav><main><h1>Headline</h1><article>
            <p>Hello <strong>world</strong>.</p><script>secret metadata</script>
            <aside>Unrelated content</aside><div hidden>Hidden text</div>
            <p>Second paragraph.</p><template>Not rendered</template>
          </article></main></body></html>"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "article.html"
            path.write_text(html, encoding="utf-8")
            page = reader.article_reader.read_article(path, 0, 1)
            self.assertEqual(page["title"], "Sample & Test")
            self.assertEqual(page["blocks"], ["Hello world."])
            self.assertEqual(page["next_offset"], 1)
            self.assertEqual(reader.article_reader.read_article(path, 1, 1)["blocks"], ["Second paragraph."])
            path.write_text("<article>One</article><article>Two</article>")
            self.assertEqual(reader.article_reader.read_article(path, 0, 1)["reason"], "multiple_content_regions")
            path.write_text("<title>Only a preview</title><nav>Menu</nav>")
            self.assertEqual(reader.article_reader.read_article(path, 0, 1)["reason"], "no_main_text")
