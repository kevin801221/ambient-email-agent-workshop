import base64
import json
import unittest
from copy import deepcopy

from normalize import FIXTURES, normalize, read_json


class ProviderLabTests(unittest.TestCase):
    def setUp(self):
        self.bindings = read_json(FIXTURES / "bindings.json")

    def convert(self, provider, batch):
        return normalize(provider, self.bindings[provider], batch)

    def test_fields_and_multipart_text(self):
        for provider, message_id, sender in (
            ("gmail", "gmail:18f042000001", "customer@example.test"),
            ("outlook", "outlook:AAMkTraining001", "supplier@example.test"),
        ):
            with self.subTest(provider=provider):
                [message] = self.convert(provider, read_json(FIXTURES / f"{provider}.json"))
                self.assertEqual(set(message), {"id", "mailbox", "sender", "subject", "body"})
                self.assertEqual(message["id"], message_id)
                self.assertEqual(message["sender"], sender)
                self.assertNotIn("<p>", message["body"])

    def test_gmail_redelivery_and_repeated_history_produce_same_single_event(self):
        batch = read_json(FIXTURES / "gmail.json")
        expected = self.convert("gmail", batch)
        batch["notification"]["message"]["messageId"] = "another-delivery"
        batch["history_response"]["history"].append(deepcopy(batch["history_response"]["history"][0]))
        self.assertEqual(self.convert("gmail", batch), expected)

    def test_missing_fetched_email_is_not_guessed(self):
        batch = read_json(FIXTURES / "gmail.json")
        batch["fetched_messages"] = []
        with self.assertRaises(KeyError):
            self.convert("gmail", batch)

    def test_gmail_label_and_history_range(self):
        batch = read_json(FIXTURES / "gmail.json")
        batch["fetched_messages"][0]["labelIds"] = ["SENT"]
        self.assertEqual(self.convert("gmail", batch), [])
        batch["history_response"]["historyId"] = "198"
        with self.assertRaisesRegex(ValueError, "覆蓋"):
            self.convert("gmail", batch)

    def test_gmail_account_and_subscription_validation(self):
        batch = read_json(FIXTURES / "gmail.json")
        change = {"emailAddress": "other@example.test", "historyId": 201}
        batch["notification"]["message"]["data"] = base64.urlsafe_b64encode(
            json.dumps(change).encode()).decode()
        with self.assertRaisesRegex(ValueError, "信箱不符"):
            self.convert("gmail", batch)
        batch["notification"]["subscription"] = "different"
        with self.assertRaisesRegex(ValueError, "訂閱"):
            self.convert("gmail", batch)

    def test_outlook_checks_each_item_in_a_batch_before_emitting_output(self):
        batch = read_json(FIXTURES / "outlook.json")
        notices = batch["notification"]["value"]
        notices.append(deepcopy(notices[0]))
        self.assertEqual(len(self.convert("outlook", batch)), 1)
        for field in ("clientState", "tenantId", "subscriptionId", "resource"):
            with self.subTest(field=field):
                invalid = deepcopy(batch)
                invalid["notification"]["value"][1][field] = "unexpected"
                with self.assertRaises(ValueError):
                    self.convert("outlook", invalid)

    def test_both_adapters_refuse_another_fetch_mailbox(self):
        for provider in self.bindings:
            batch = read_json(FIXTURES / f"{provider}.json")
            batch["fetch_mailbox"] = "other@example.test"
            with self.subTest(provider=provider), self.assertRaisesRegex(ValueError, "信箱"):
                self.convert(provider, batch)


if __name__ == "__main__":
    unittest.main()
