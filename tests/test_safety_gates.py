import unittest
from unittest.mock import patch

import bot


class ApprovalAndUploadSafetyTests(unittest.TestCase):
    def _callback(self, update_id, sender_id, message_id, data, chat_id="-100123"):
        return {
            "update_id": update_id,
            "callback_query": {
                "id": f"callback-{update_id}",
                "from": {"id": sender_id},
                "message": {"message_id": message_id, "chat": {"id": chat_id}},
                "data": data,
            },
        }

    def test_only_configured_sender_and_exact_preview_can_approve(self):
        updates = [
            self._callback(1, 999, 55, "approve:job123"),
            self._callback(2, 123, 54, "approve:job123"),
            self._callback(3, 123, 55, "approve:job123"),
        ]
        calls = []

        def fake_telegram_api(method, payload=None, timeout=45):
            calls.append((method, payload or {}))
            if method == "getUpdates":
                return updates
            return {}

        with patch.object(bot, "TELEGRAM_BOT_TOKEN", "test-token"), \
             patch.object(bot, "TELEGRAM_CHAT_ID", "-100123"), \
             patch.object(bot, "TELEGRAM_APPROVER_ID", "123"), \
             patch.object(bot, "APPROVAL_TIMEOUT_SECONDS", 30), \
             patch.object(bot, "telegram_api", side_effect=fake_telegram_api), \
             patch.object(bot.time, "time", return_value=0):
            decision = bot.wait_for_approval("job123", 55)

        self.assertEqual(decision, "approved")
        answered = [payload for method, payload in calls if method == "answerCallbackQuery"]
        self.assertEqual([item["text"] for item in answered],
                         ["Unauthorized", "This approval request is no longer active.", "APPROVED"])
        edits = [payload for method, payload in calls if method == "editMessageReplyMarkup"]
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["message_id"], 55)

    def test_upload_disabled_fails_before_youtube_credentials_or_network(self):
        with patch.object(bot, "ENABLE_YOUTUBE_UPLOAD", False), \
             patch.object(bot, "get_youtube_service") as get_service:
            with self.assertRaisesRegex(RuntimeError, "Upload disabled"):
                bot.upload_to_youtube("does-not-need-to-exist.mp4", {"title": "Test"})
        get_service.assert_not_called()


if __name__ == "__main__":
    unittest.main()
