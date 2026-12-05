import sqlite3
import unittest
from unittest.mock import patch
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("sandbox_mail", Path(__file__).with_name("mailbox.py"))
mail = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mail)


class SelfMailTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.me = "learner@example.test"
        self.title = "[Ambient Workshop] demo"
        for name, value in (("identity", self.me), ("draft", "id-1"),
                            ("inspect_draft", (self.title, [self.me], mail.TEXT)), ("send", {})):
            stub = patch.object(mail, name, return_value=value)
            setattr(self, name, stub.start())
            self.addCleanup(stub.stop)
        self.call("draft")

    def call(self, action, confirm=None):
        return mail.process(self.db, "gmail", "demo", action, "mock-token", confirm)

    def test_existing_draft_is_not_recreated(self):
        with self.assertRaises(ValueError):
            self.call("draft")
        self.draft.assert_called_once()

    def test_inspect_and_explicit_send_once(self):
        self.assertEqual(self.call("inspect")["body"], mail.TEXT)
        with self.assertRaises(ValueError):
            self.call("send", "other@example.test")
        self.assertEqual(self.call("send", self.me)["state"], "accepted")
        with self.assertRaises(ValueError):
            self.call("send", self.me)
        self.send.assert_called_once()

    def test_edited_remote_recipient_blocks_send(self):
        self.inspect_draft.return_value = self.title, [self.me, "other@example.test"], mail.TEXT
        with self.assertRaises(ValueError):
            self.call("send", self.me)
        self.send.assert_not_called()

    def test_timeout_stays_unknown_without_retries(self):
        self.send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.call("send", self.me)
        self.assertEqual(self.call("status")["state"], "sending_unknown")
        with self.assertRaises(ValueError):
            self.call("send", self.me)
        self.send.assert_called_once()


class RemotePayloadTests(unittest.TestCase):
    def test_gmail_mime_roundtrip(self):
        account = "self@example.test"
        subject = "[Ambient Workshop] class-01"
        with patch.object(mail, "api", return_value={"id": "draft-1"}) as post:
            self.assertEqual(mail.draft("gmail", account, subject, "token"), "draft-1")
        message = post.call_args.args[3]
        with patch.object(mail, "api", return_value=message):
            self.assertEqual(mail.inspect_draft("gmail", "draft-1", "token"),
                             (subject, [account], mail.TEXT))

    def test_graph_create_read_and_send_requests(self):
        account = "self@example.test"
        subject = "[Ambient Workshop] class-02"
        with patch.object(mail, "api", return_value={"id": "opaque/id"}) as post:
            self.assertEqual(mail.draft("outlook", account, subject, "token"), "opaque/id")
        graph_record = dict(post.call_args.args[3], isDraft=True, hasAttachments=False)
        with patch.object(mail, "api", return_value=graph_record) as get:
            self.assertEqual(mail.inspect_draft("outlook", "opaque/id", "token"),
                             (subject, [account], mail.TEXT))
            self.assertIn("opaque%2Fid", get.call_args.args[1])
        with patch.object(mail, "api", return_value={}) as send:
            mail.send("outlook", "opaque/id", "token")
            send.assert_called_once_with("POST", mail.GRAPH + "/messages/opaque%2Fid/send", "token")
