"""Deterministic tests for Telegram approval authorization and callback handling."""
import unittest
from unittest.mock import patch

import bot


def callback_update(*, update_id=10, chat_id="12345", sender_id="67890",
                    message_id=77, data="approve:job-1"):
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb-{update_id}",
            "from": {"id": int(sender_id)},
            "data": data,
            "message": {
                "message_id": message_id,
                "chat": {"id": int(chat_id)},
            },
        },
    }


class TelegramApprovalTests(unittest.TestCase):
    def setUp(self):
        self.chat_id = bot.TELEGRAM_CHAT_ID
        self.approver_id = bot.TELEGRAM_APPROVER_ID
        self.timeout = bot.APPROVAL_TIMEOUT_SECONDS
        bot.TELEGRAM_CHAT_ID = "12345"
        bot.TELEGRAM_APPROVER_ID = "67890"
        bot.APPROVAL_TIMEOUT_SECONDS = 30

    def tearDown(self):
        bot.TELEGRAM_CHAT_ID = self.chat_id
        bot.TELEGRAM_APPROVER_ID = self.approver_id
        bot.APPROVAL_TIMEOUT_SECONDS = self.timeout

    def run_with_update(self, update, expected):
        calls = []

        def fake_api(method, params, timeout=None):
            calls.append((method, params))
            if method == "getUpdates":
                return [update]
            return {"ok": True}

        with patch.object(bot, "telegram_api", side_effect=fake_api):
            result = bot.wait_for_approval("job-1", 77)

        self.assertEqual(result, expected)
        self.assertIn("answerCallbackQuery", [method for method, _ in calls])
        self.assertIn("editMessageReplyMarkup", [method for method, _ in calls])

    def test_authorized_approve_callback_is_accepted(self):
        self.run_with_update(callback_update(), "approved")

    def test_authorized_reject_callback_is_accepted(self):
        self.run_with_update(
            callback_update(data="reject:job-1"), "rejected"
        )

    def test_unauthorized_sender_is_ignored(self):
        calls = []
        responses = [
            [callback_update(sender_id="99999")],
            [callback_update(update_id=11)],
        ]

        def fake_api(method, params, timeout=None):
            calls.append(method)
            if method == "getUpdates":
                return responses.pop(0)
            return {"ok": True}

        with patch.object(bot, "telegram_api", side_effect=fake_api):
            result = bot.wait_for_approval("job-1", 77)

        self.assertEqual(result, "approved")
        self.assertEqual(calls.count("answerCallbackQuery"), 2)

    def test_stale_job_callback_is_ignored(self):
        calls = []
        responses = [
            [callback_update(data="approve:old-job")],
            [callback_update(update_id=11)],
        ]

        def fake_api(method, params, timeout=None):
            calls.append(method)
            if method == "getUpdates":
                return responses.pop(0)
            return {"ok": True}

        with patch.object(bot, "telegram_api", side_effect=fake_api):
            result = bot.wait_for_approval("job-1", 77)

        self.assertEqual(result, "approved")
        self.assertEqual(calls.count("answerCallbackQuery"), 2)

    def test_timeout_returns_pending_without_upload_decision(self):
        bot.APPROVAL_TIMEOUT_SECONDS = 5
        with (
            patch.object(bot, "telegram_api", return_value=[]),
            patch.object(bot.time, "time", side_effect=[0, 10]),
            patch.object(bot.time, "sleep"),
        ):
            result = bot.wait_for_approval("job-1", 77)
        self.assertEqual(result, "pending")


if __name__ == "__main__":
    unittest.main()
