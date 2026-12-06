import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MODULE = Path(__file__).resolve().parent


class GmailStateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.daily("init", "--mailbox", "learner@example.test")

    def run_cli(self, script, options, *args, input=None, check=True):
        return subprocess.run(
            [sys.executable, str(MODULE / script), *options, *args],
            input=input,
            text=True,
            capture_output=True,
            check=check,
        )

    def daily(self, *args, **options):
        return self.run_cli("daily_state.py", ["--state-dir", str(self.state)], *args, **options)

    def feedback(self, *args, **options):
        return json.loads(self.run_cli(
            "feedback.py", ["--db", str(self.state / "draft-feedback.sqlite3")], *args, **options
        ).stdout)

    def test_plan_and_monotonic_checkpoint(self):
        first = json.loads(self.daily("plan").stdout)
        self.assertEqual(first["expected_mailbox"], "learner@example.test")
        self.assertIn("in:inbox", first["gmail_query"])
        upper = first["before"]
        self.daily("commit", str(upper))
        self.daily("commit", str(upper - 10))
        self.assertEqual(json.loads(self.daily("plan").stdout)["after"], upper - 1)
        self.assertNotEqual(self.daily("init", "--mailbox", "other@example.test", check=False).returncode, 0)
        self.assertEqual(json.loads(self.daily("plan").stdout)["expected_mailbox"], "learner@example.test")

    def test_only_one_reservation_per_active_thread(self):
        with ThreadPoolExecutor(max_workers=2) as runner:
            records = list(runner.map(
                lambda source: (source, self.feedback("reserve", source, "fake-thread")),
                ("fake-one", "fake-two"),
            ))
        winner, = [source for source, result in records if result["can_create"]]
        self.assertIn("thread_in_use", [result["status"] for _, result in records])
        self.feedback("record", winner, "fake-draft", "--message-id", "fake-message-a")
        self.assertEqual(self.feedback("observe", input="[]")["missing"], 0)
        changed = self.feedback("observe", "--complete", input=json.dumps([
            {"draft_id": "fake-draft", "message_id": "fake-message-b"}
        ]))
        self.assertEqual(changed["changed"][0]["before_message_id"], "fake-message-a")
        self.assertEqual(changed["changed"][0]["after_message_id"], "fake-message-b")
        self.assertEqual(self.feedback("observe", "--complete", input="[]")["missing"], 1)
        self.assertTrue(self.feedback("reserve", "fake-three", "fake-thread")["can_create"])

    def test_eval_export_keeps_observed_separate_and_skips_fixtures(self):
        self.daily("record", "fake-source", "fake-thread", "reply", "drafted")
        self.daily("record", "fake-fixture", "fake-test-thread", "reference", "drafted", "--fixture")
        self.daily("correct", "fake-source", "human")
        self.feedback("reserve", "fake-source", "fake-thread")
        self.feedback("record", "fake-source", "fake-draft", "--message-id", "fake-revision")
        self.feedback("tag", "fake-source", "tone", "--observed", "--summary-stdin", input="加上致謝。")
        self.feedback("tag", "fake-source", "classification", "--category", "human")
        rows = self.daily("export").stdout.splitlines()
        row, = map(json.loads, rows)
        self.assertEqual(row["source_id"], "fake-source")
        self.assertEqual(row["category"], "human")
        self.assertEqual(row["initial_category"], "reply")
        self.assertEqual(len(row["classification_corrections"]), 1)
        self.assertEqual([e["kind"] for e in row["draft_feedback"]], ["revision_note", "user_feedback"])
        self.assertEqual(len(self.daily("export", "--include-fixtures").stdout.splitlines()), 2)

    def test_rejects_email_in_summary(self):
        response = self.daily(
            "record", "fake-source", "fake-thread", "reply", "drafted",
            "--summary-stdin", input="例子 learner@example.test", check=False
        )
        self.assertNotEqual(response.returncode, 0)
        self.assertEqual(self.daily("export").stdout, "")


if __name__ == "__main__":
    unittest.main()
