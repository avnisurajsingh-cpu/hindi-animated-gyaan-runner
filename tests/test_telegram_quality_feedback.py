import unittest
from unittest.mock import patch

import bot


def update(update_id, data, message_id=77, sender_id=67890, chat_id=12345):
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb-{update_id}",
            "from": {"id": sender_id},
            "data": data,
            "message": {"message_id": message_id, "chat": {"id": chat_id}},
        },
    }


class TelegramQualityFeedbackTests(unittest.TestCase):
    def test_feedback_callback_is_saved_and_does_not_end_approval_poll(self):
        calls = []
        responses = [
            [update(1, "feedback:3d_quality:job-1")],
            [update(2, "approve:job-1")],
        ]

        def fake_api(method, payload=None, timeout=45):
            calls.append((method, payload or {}))
            if method == "getUpdates":
                return responses.pop(0)
            return {"ok": True}

        feedback = []
        with (
            patch.object(bot, "TELEGRAM_CHAT_ID", "12345"),
            patch.object(bot, "TELEGRAM_APPROVER_ID", "67890"),
            patch.object(bot, "APPROVAL_TIMEOUT_SECONDS", 30),
            patch.object(bot, "telegram_api", side_effect=fake_api),
            patch.object(bot.time, "time", return_value=0),
        ):
            decision = bot.wait_for_approval(
                "job-1", 77, feedback_callback=feedback.append
            )

        self.assertEqual(decision, "approved")
        self.assertEqual(feedback, ["3d_quality"])
        answered = [payload["text"] for method, payload in calls
                    if method == "answerCallbackQuery"]
        self.assertEqual(answered, ["Feedback saved for the next production.", "APPROVED"])


if __name__ == "__main__":
    unittest.main()
