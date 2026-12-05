"""Real StateGraph tests. Run with the optional requirements installed."""

import importlib.util
import tempfile
from contextlib import ExitStack
import unittest
from pathlib import Path
from unittest.mock import patch

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langsmith import tracing_context

from lab import build_graph


def sample(subject):
    return {
        "mailbox": "team@example.test", "id": "test-42",
        "sender": "reader@example.test", "subject": subject, "body": "這是一封合成信。",
    }


class EmailGraphTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        contexts.enter_context(tracing_context(enabled=False))
        self.db = str(Path(directory.name) / "graph.sqlite3")
        self.config = {"configurable": {"thread_id": "test-42"}}

    def test_ignore_and_notify_end_without_review(self):
        with SqliteSaver.from_conn_string(self.db) as saver:
            graph = build_graph(saver)
            for route, subject in [("ignore", "每週電子報"), ("notify", "緊急停機")]:
                with self.subTest(route=route):
                    config = {"configurable": {"thread_id": route}}
                    result = graph.invoke({"message": sample(subject)}, config)
                    self.assertEqual(result["status"], route)
                    self.assertNotIn("draft", result)
                    self.assertFalse(graph.get_state(config).next)

    def test_edit_and_approve_after_reopen(self):
        with SqliteSaver.from_conn_string(self.db) as saver:
            graph = build_graph(saver)
            result = graph.invoke({"message": sample("專案進度")}, self.config)
            pending = result["__interrupt__"][0].value
            self.assertEqual(pending["recipient"], "reader@example.test")
            self.assertTrue(pending["draft"])
            self.assertEqual(graph.get_state(self.config).next, ("human_review",))
            self.assertNotIn("approved_text", result)

        # Recreate both the graph and saver, as a later CLI invocation would.
        with SqliteSaver.from_conn_string(self.db) as saver:
            graph = build_graph(saver)
            decision = {"action": "approve", "text": "請問要優先確認哪個里程碑？"}
            result = graph.invoke(Command(resume=decision), self.config)
            self.assertEqual(result["status"], "approved")
            self.assertEqual(result["approved_text"], decision["text"])
            self.assertFalse(graph.get_state(self.config).next)

    def test_reject_produces_no_approved_text(self):
        with SqliteSaver.from_conn_string(self.db) as saver:
            graph = build_graph(saver)
            graph.invoke({"message": sample("安排會議")}, self.config)
            result = graph.invoke(Command(resume={"action": "reject"}), self.config)
            self.assertEqual(result["status"], "rejected")
            self.assertNotIn("approved_text", result)

    def test_explicit_model_only_runs_on_draft_before_review(self):
        with patch("lab.model_draft", return_value=lambda state: "合成草稿") as model:
            with SqliteSaver.from_conn_string(self.db) as saver:
                graph = build_graph(saver)
                graph.invoke({"message": sample("緊急停機"), "model": "sample"},
                             {"configurable": {"thread_id": "urgent"}})
                model.assert_not_called()
                result = graph.invoke({"message": sample("進度"), "model": "sample"},
                                      self.config)
                self.assertEqual(result["draft"], "合成草稿")
                graph.invoke(Command(resume={"action": "approve"}), self.config)
                model.assert_called_once_with("sample")


    @unittest.skipUnless(importlib.util.find_spec("langchain_openai"), "選修模型套件未安裝")
    def test_prompt_model_parser_chain_offline(self):
        from langchain_core.language_models.fake_chat_models import FakeListChatModel
        from lab import model_draft

        model = FakeListChatModel(responses=["請問這次希望先了解哪一項工作？"])
        with patch("langchain_openai.ChatOpenAI", return_value=model) as provider:
            draft = model_draft("classroom-model")({
                "message": sample("詢問專案進度"), "kind": "progress"
            })
        self.assertEqual(draft, "請問這次希望先了解哪一項工作？")
        provider.assert_called_once_with(model="classroom-model", timeout=30, max_retries=1)


if __name__ == "__main__":
    unittest.main()
