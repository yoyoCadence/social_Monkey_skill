"""Coverage for anonymous ChatGPT shares and selected local exports."""

import json
import subprocess
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import read_social as reader


SHARE_ID = "11111111-1111-4111-8111-111111111111"
CONVERSATION_ID = "22222222-2222-4222-8222-222222222222"
SHARE = f"https://chatgpt.com/share/{SHARE_ID}"
PROJECT_CHAT = f"https://chatgpt.com/g/g-p-example-project/c/{CONVERSATION_ID}"


def document(rows, canonical=SHARE):
    payload = json.dumps({"rows": rows}, ensure_ascii=False)
    return (f'<title>範例</title><link rel="canonical" href="{canonical}">'
            f'<script id="octane-conversation-transcript" type="application/json">{payload}</script>'
            '<script>throw new Error("never execute scripts")</script>').encode()


def user_row(text="測試問題"):
    return {"frame": {"role": "user", "id": "user-message", "text": text}}


def assistant_row(**body):
    return {"frame": {"role": "assistant", "id": "assistant-message"},
            "source": {"messageId": "assistant-message", "publicShareId": SHARE_ID,
                       "status": "complete", **body}}


def export_node(parent, role, parts, metadata=None, **fields):
    return {"parent": parent, "message": {
        "author": {"role": role}, "metadata": metadata or {},
        "content": {"content_type": "text", "parts": parts}, **fields,
    }}


class ChatGPTReaderTests(unittest.TestCase):
    def public_read(self, raw, offset=0, limit=20):
        with patch.object(reader, "build_opener") as build:
            response = MagicMock()
            response.headers = Message()
            response.headers["Content-Type"] = "text/html; charset=UTF-8"
            response.read.return_value = raw
            open_page = build.return_value.open
            open_page.return_value.__enter__.return_value = response
            result = reader.read_chatgpt(SHARE, None, offset, limit)
            open_page.assert_called_once()
            request = open_page.call_args.args[0]
            self.assertEqual(request.full_url, SHARE)
            self.assertEqual(request.get_header("Sec-fetch-mode"), "navigate")
            self.assertIsNone(request.get_header("Cookie"))
            self.assertIsNone(request.get_header("Authorization"))
            self.assertIsInstance(build.call_args.args[0], reader.NoRedirect)
            return result

    def test_routes_keep_public_share_and_private_ids_separate(self):
        self.assertEqual(reader.route_url(SHARE + "?utm_source=test")["url"], SHARE)
        alias = SHARE.replace("chatgpt.com", "chat.openai.com")
        self.assertEqual(reader.route_url(alias)["kind"], "chatgpt_share")
        self.assertEqual(reader.route_url(PROJECT_CHAT)["content_id"], CONVERSATION_ID)
        self.assertEqual(reader.route_url(PROJECT_CHAT)["kind"], "chatgpt_conversation")
        self.assertEqual(reader.route_url(SHARE.replace("chatgpt.com", "other.chatgpt.com"))["platform"], "web")
        with self.assertRaisesRegex(ValueError, "credential"):
            reader.route_url(SHARE + "?access_token=secret")
        with patch.object(reader, "build_opener") as build:
            result = reader.read_chatgpt(PROJECT_CHAT, None, 0, 20)
            self.assertEqual(result["reason"], "requires_authorized_source")
            self.assertEqual(result["messages"], [])
            build.assert_not_called()

    def test_reads_markdown_in_order_and_pages(self):
        markdown = "範例 & 內容\n\n```python\nprint(1)\n```"
        markup = document([user_row(), assistant_row(markdown=markdown)])
        first = self.public_read(markup, limit=1)
        last = self.public_read(markup, offset=first["next_offset"], limit=1)
        self.assertEqual(first["status"], "transcript")
        self.assertEqual(first["title"], "範例")
        self.assertEqual(first["total_messages"], 2)
        self.assertEqual(first["messages"][0]["role"], "user")
        self.assertEqual(last["messages"][0]["text"], markdown)
        self.assertIsNone(last["next_offset"])

    def test_reports_fallback_and_refuses_preview_wrong_id_or_ambiguous_data(self):
        markup = document([user_row(), assistant_row(markdown="", dil={"fallbackMarkdown": "回覆", "code": "ignore"})])
        partial = self.public_read(markup)
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(partial["messages"][1]["text"], "回覆")
        self.assertEqual(self.public_read(b"<title>A share preview</title>")["reason"], "no_transcript_payload")
        wrong_url = "https://chatgpt.com/share/" + CONVERSATION_ID
        self.assertEqual(self.public_read(document([user_row()], wrong_url))["reason"], "unverified_share_id")
        wrong_message = document([assistant_row(markdown="unrelated", publicShareId=CONVERSATION_ID)])
        self.assertEqual(self.public_read(wrong_message)["reason"], "transcript_identity_mismatch")
        self.assertEqual(self.public_read(markup + markup)["reason"], "ambiguous_transcript")

    def test_reports_unavailable_or_redirect_without_following(self):
        for status, reason in ((302, "redirect_refused"), (403, "access_restricted"),
                               (404, "share_unavailable"), (503, "upstream_unavailable")):
            with self.subTest(status=status), patch.object(reader, "build_opener") as build:
                build.return_value.open.side_effect = HTTPError(SHARE, status, "", {}, None)
                result = reader.read_chatgpt(SHARE, None, 0, 20)
                self.assertEqual(result["reason"], reason)
                self.assertEqual(result["messages"], [])
                build.return_value.open.assert_called_once()

    def test_export_reads_only_exact_conversation_and_active_visible_branch(self):
        conversation = {
            "conversation_id": CONVERSATION_ID, "title": "指定對話", "current_node": "answer",
            "mapping": {
                "root": {"parent": None, "message": None},
                "hidden": export_node("root", "system", ["internal"]),
                "question": export_node("hidden", "user", ["問題"]),
                "alternate": export_node("question", "assistant", ["另一個分支"]),
                "thinking": export_node("question", "assistant", ["analysis"], channel="analysis"),
                "injected": export_node("thinking", "user", ["hidden"], {"is_visually_hidden_from_conversation": True}),
                "answer": export_node("injected", "assistant", ["可見回答", {"asset_pointer": "omitted"}], channel="final"),
            },
        }
        unrelated = {"id": SHARE_ID, "title": "其他對話"}
        with tempfile.TemporaryDirectory() as directory, patch.object(reader, "build_opener") as build:
            export = Path(directory) / "conversations.json"
            export.write_text(json.dumps([unrelated, conversation]), encoding="utf-8")
            result = reader.read_chatgpt(PROJECT_CHAT, export, 0, 20)
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["source"], "chatgpt_export")
            self.assertEqual(result["title"], "指定對話")
            self.assertEqual([row["text"] for row in result["messages"]], ["問題", "可見回答"])
            index = json.loads(subprocess.check_output([
                sys.executable, reader.__file__, "chatgpt", "--index", "--offset", "1",
                "--export", str(export), "--", PROJECT_CHAT,
            ]))
            self.assertEqual(index["output"], "message_index")
            self.assertEqual(index["messages"], [
                {"role": "assistant", "id": "answer", "offset": 1, "characters": 4, "preview": "可見回答"},
            ])
            export.write_text(json.dumps([unrelated]), encoding="utf-8")
            self.assertEqual(reader.read_chatgpt(PROJECT_CHAT, export, 0, 20)["reason"], "conversation_not_in_export")
            conversation["mapping"]["root"]["parent"] = "answer"
            export.write_text(json.dumps(conversation), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid active conversation branch"):
                reader.read_chatgpt(PROJECT_CHAT, export, 0, 20)
            build.assert_not_called()

    def test_select_one_export_from_zip_without_copying_hidden_or_account_data(self):
        conversation = {
            "id": CONVERSATION_ID, "title": "選定對話", "current_node": "answer",
            "account_email": "do-not-copy@example.com",
            "mapping": {
                "private": export_node(None, "system", ["hidden system"]),
                "question": export_node("private", "user", ["使用者文字"]),
                "answer": export_node("question", "assistant", ["可見回覆"], channel="final"),
                "alternate": export_node("question", "assistant", ["alternate branch"], channel="final"),
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "export.zip"
            output = Path(directory) / "one-chat.json"
            with ZipFile(archive, "w") as bundle:
                bundle.writestr("conversations-000.json", json.dumps([{"id": SHARE_ID, "title": "unrelated"}]))
                bundle.writestr("conversations-001.json", json.dumps([conversation]))
                bundle.writestr("user.json", "private account record")
                bundle.writestr("../../untrusted.html", "must not be extracted")

            result = json.loads(subprocess.check_output([
                sys.executable, reader.__file__, "chatgpt-select", "--export", str(archive),
                "--output", str(output), "--", PROJECT_CHAT,
            ]))
            self.assertEqual(result["messages_written"], 2)
            raw = output.read_text(encoding="utf-8")
            for value in ("unrelated", "do-not-copy", "private account record", "hidden system", "alternate branch"):
                self.assertNotIn(value, raw)
            page = reader.read_chatgpt(PROJECT_CHAT, output, 0, 20)
            self.assertEqual([m["text"] for m in page["messages"]], ["使用者文字", "可見回覆"])
            with self.assertRaises(FileExistsError):
                reader.chatgpt_reader.select_export(reader.route_url(PROJECT_CHAT), archive, output)
