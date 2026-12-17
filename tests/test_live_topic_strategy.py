import unittest
from unittest.mock import patch

from scripts.check_topic_strategy_live import verify_live_topic


class LiveTopicStrategyTests(unittest.TestCase):
    def test_live_topic_check_accepts_unique_model_generated_topic(self):
        topic = "आपातकालीन बचत का लक्ष्य कैसे तय करें"
        with patch("scripts.check_topic_strategy_live.freellm_json", return_value={"topic": topic}):
            result = verify_live_topic()
        self.assertEqual(result["topic"], topic)
        self.assertEqual(result["duplicate_check"], "passed")

    def test_live_topic_check_rejects_curated_fallback_as_live_success(self):
        with patch("scripts.check_topic_strategy_live.freellm_json", side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError, "model-generated topic"):
                verify_live_topic()


if __name__ == "__main__":
    unittest.main()
