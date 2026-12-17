import json
import unittest
import urllib.error
from unittest.mock import patch

import analytics_report


class AnalyticsLLMFallbackTests(unittest.TestCase):
    def test_uses_freellm_when_gemini_is_unavailable(self):
        failure = urllib.error.HTTPError(
            "https://example.invalid", 429, "rate limited", {}, None
        )
        with patch("freellm_fallback.is_configured", return_value=True), \
             patch("freellm_fallback.freellm_json", return_value={"topic_directions": ["बजट"]}) as fallback, \
             patch("urllib.request.urlopen", side_effect=failure):
            result = analytics_report.generate_recommendations(
                {"videos": [{"title": "बचत", "views": 100}]}, "gemini-test-key"
            )
        self.assertEqual(result["status"], "generated")
        self.assertEqual(result["provider"], "freellm")
        self.assertEqual(result["insights"]["topic_directions"], ["बजट"])
        fallback.assert_called_once()

    def test_uses_freellm_when_gemini_key_is_absent(self):
        with patch("freellm_fallback.is_configured", return_value=True), \
             patch("freellm_fallback.freellm_json", return_value={"experiments": []}) as fallback:
            result = analytics_report.generate_recommendations(
                {"videos": [{"title": "बचत", "views": 100}]}, ""
            )
        self.assertEqual(result["provider"], "freellm")
        fallback.assert_called_once()

    def test_skips_when_no_video_data_or_llm_provider_exists(self):
        with patch("freellm_fallback.is_configured", return_value=False):
            result = analytics_report.generate_recommendations({"videos": []}, "")
        self.assertEqual(result["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
