import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ambient_email.cli import DEFAULT_MAILBOX, evaluate
from ambient_email.core import Message, classify
from ambient_email.store import InboxStore
from ambient_email.streams import ingest_file


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.path = self.directory / "workshop.sqlite3"
        self.mail = Message("event-1", DEFAULT_MAILBOX, "client@example.test", "專案進度", "有更新嗎？")

    def test_triage_regression_and_failure_detection(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(evaluate(), 0)
            wrong = self.directory / "wrong.jsonl"
            wrong.write_text(json.dumps({"subject": "電子報", "body": "每週快訊",
                                         "route": "draft", "kind": "progress"}), encoding="utf-8")
            self.assertEqual(evaluate(wrong), 1)

    def test_sensitive_request_precedes_routine_content(self):
        msg = replace(self.mail, body="也請確認新的收款帳戶")
        self.assertEqual(classify(msg), ("notify", "finance"))

    def test_approval_is_required_and_durable(self):
        with InboxStore(self.path) as store:
            item, created = store.ingest(self.mail)
            self.assertTrue(created)
            self.assertEqual(item["status"], "pending_review")
            self.assertEqual(store.outbox(DEFAULT_MAILBOX), [])
        with InboxStore(self.path) as store:
            store.review(DEFAULT_MAILBOX, self.mail.id, "approve", "已校訂的回覆")
            store.review(DEFAULT_MAILBOX, self.mail.id, "approve", "已校訂的回覆")
            existing, created = store.ingest(self.mail)
            self.assertFalse(created)
            self.assertEqual(existing["status"], "sent_simulated")
            self.assertEqual([item["body"] for item in store.outbox(DEFAULT_MAILBOX)], ["已校訂的回覆"])
            self.assertNotEqual(existing["draft"], store.outbox(DEFAULT_MAILBOX)[0]["body"])
            with self.assertRaises(ValueError):
                store.review(DEFAULT_MAILBOX, self.mail.id, "approve", "全新的內容")

    def test_rejection_is_final_and_idempotent(self):
        with InboxStore(self.path) as store:
            store.ingest(self.mail)
            for _ in range(2):
                self.assertEqual(store.review(DEFAULT_MAILBOX, self.mail.id, "reject"), "rejected")
            with self.assertRaises(ValueError):
                store.review(DEFAULT_MAILBOX, self.mail.id, "approve")
            self.assertEqual(store.outbox(DEFAULT_MAILBOX), [])

    def test_notification_and_ignore_cannot_be_approved(self):
        with InboxStore(self.path) as store:
            for subject in ("網站停機", "電子報"):
                row, _ = store.ingest(replace(self.mail, id=subject, subject=subject))
                self.assertIsNone(row["draft"])
                with self.assertRaises(ValueError):
                    store.review(DEFAULT_MAILBOX, row["id"], "approve")
            self.assertEqual(store.outbox(DEFAULT_MAILBOX), [])

    def test_input_validation_and_duplicate_conflict(self):
        with self.assertRaises(ValueError):
            Message.from_dict({"subject": "少了其他欄位"})
        with InboxStore(self.path) as store:
            store.ingest(self.mail)
            with self.assertRaises(ValueError):
                store.ingest(replace(self.mail, body="同一來源 ID，內文不同"))
            self.assertEqual(store.show(DEFAULT_MAILBOX, self.mail.id)["body"], self.mail.body)

    def test_edits_only_affect_later_drafts_after_confirmed_scoped_preference(self):
        with InboxStore(self.path) as store:
            first, _ = store.ingest(self.mail)
            store.review(DEFAULT_MAILBOX, first["id"], "approve", "- 確認中的進度")
            second, _ = store.ingest(replace(self.mail, id="event-2"))
            self.assertNotIn("\n- ", second["draft"])
            with self.assertRaises(ValueError):
                store.remember(DEFAULT_MAILBOX, "progress", "bullets", confirmed=False)
            store.remember(DEFAULT_MAILBOX, "progress", "bullets", confirmed=True)
        with InboxStore(self.path) as store:
            later, _ = store.ingest(replace(self.mail, id="event-3"))
            meeting, _ = store.ingest(replace(self.mail, id="event-4", subject="安排會議"))
            other, _ = store.ingest(replace(self.mail, mailbox="other@example.test"))
            self.assertEqual(later["status"], "pending_review")
            self.assertIn("\n- ", later["draft"])
            self.assertNotIn("\n- ", meeting["draft"])
            self.assertNotIn("\n- ", other["draft"])
            self.assertEqual(store.outbox("other@example.test"), [])
            self.assertEqual(store.show(DEFAULT_MAILBOX, first["id"])["draft"], first["draft"])

    def test_learning_requires_review_format_change_and_explicit_confirmation(self):
        final = "- 專案甲確定週五交付。\n- 客製細節僅供這次回覆。"
        with InboxStore(self.path) as store:
            store.ingest(self.mail)
            with self.assertRaises(ValueError):
                store.learn(DEFAULT_MAILBOX, self.mail.id)
            store.review(DEFAULT_MAILBOX, self.mail.id, "approve", final)
            candidate = store.learn(DEFAULT_MAILBOX, self.mail.id)
            self.assertEqual(candidate["style"], "bullets")
            self.assertFalse(candidate["recorded"])
            interim, _ = store.ingest(replace(self.mail, id="before-confirmation"))
            self.assertNotIn("\n- ", interim["draft"])
            store.learn(DEFAULT_MAILBOX, self.mail.id, confirmed=True)
            later, _ = store.ingest(replace(self.mail, id="after-confirmation"))
            self.assertIn("\n- ", later["draft"])
            self.assertNotIn("週五交付", later["draft"])
            self.assertNotIn("客製細節", later["draft"])
            store.remember(DEFAULT_MAILBOX, "progress", "paragraph", confirmed=True)
            store.learn(DEFAULT_MAILBOX, self.mail.id, confirmed=True)
            third, _ = store.ingest(replace(self.mail, id="after-replay"))
            self.assertNotIn("\n- ", third["draft"])

    def test_no_format_change_produces_no_memory(self):
        with InboxStore(self.path) as store:
            store.ingest(self.mail)
            store.review(DEFAULT_MAILBOX, self.mail.id, "approve")
            self.assertIsNone(store.learn(DEFAULT_MAILBOX, self.mail.id, confirmed=True))

    def test_concurrent_approvals_write_once(self):
        with InboxStore(self.path) as store:
            store.ingest(self.mail)

        def approve(_):
            with InboxStore(self.path) as store:
                return store.review(DEFAULT_MAILBOX, self.mail.id, "approve")

        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(list(pool.map(approve, range(3))), ["sent_simulated"] * 3)
        with InboxStore(self.path) as store:
            self.assertEqual(len(store.outbox(DEFAULT_MAILBOX)), 1)

    def test_bad_line_does_not_block_following_events(self):
        path = self.directory / "batch.jsonl"
        path.write_text("not json\n" + (ROOT / "examples" / "inbox.jsonl").read_text(encoding="utf-8"),
                        encoding="utf-8")
        with InboxStore(self.path) as store, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ingest_file(store, path, lambda _: None), 1)
            self.assertEqual(len(store.list_messages(DEFAULT_MAILBOX)), 3)

    def test_watcher_picks_up_files_created_after_startup(self):
        incoming = self.directory / "incoming"
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        with subprocess.Popen(
            [sys.executable, "-m", "ambient_email", "--db", str(self.path), "watch", str(incoming),
             "--interval", "0.05", "--cycles", "20"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        ) as proc:
            try:
                deadline = time.monotonic() + 5
                while not incoming.is_dir() and proc.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(incoming.is_dir())
                staged = incoming / "one.tmp"
                staged.write_bytes((ROOT / "examples" / "inbox.jsonl").read_bytes())
                staged.replace(incoming / "one.jsonl")
                stdout, stderr = proc.communicate(timeout=8)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        self.assertEqual(proc.returncode, 0, stderr)
        self.assertIn("新增 demo-003", stdout)
        with InboxStore(self.path) as store:
            self.assertEqual(len(store.list_messages(DEFAULT_MAILBOX)), 3)
            self.assertEqual(store.outbox(DEFAULT_MAILBOX), [])


if __name__ == "__main__":
    unittest.main()
