import unittest
from scripts.check_llm_config import validate_llm_config


class LLMConfigPreflightTests(unittest.TestCase):
    def test_gemini_only_is_rejected_without_required_freellm_fallback(self):
        self.assertEqual(validate_llm_config("gemini-key", ""), (False, 0, 0))

    def test_valid_freellm_pool_is_accepted(self):
        raw = '{"byPlatform":{"groq":{"enabled":true,"baseURL":"https://api.groq.com/openai/v1","apiKey":"secret","preferredModels":["model"]}}}'
        self.assertEqual(validate_llm_config("", raw), (True, 1, 1))

    def test_disabled_only_pool_without_gemini_is_rejected(self):
        raw = '{"byPlatform":{"groq":{"enabled":false,"baseURL":"https://api.groq.com/openai/v1","apiKey":"secret","preferredModels":["model"]}}}'
        self.assertEqual(validate_llm_config("", raw), (False, 1, 0))


    def test_disabled_only_pool_is_rejected_even_when_gemini_exists(self):
        raw = '{"byPlatform":{"groq":{"enabled":false,"baseURL":"https://api.groq.com/openai/v1","apiKey":"secret","preferredModels":["model"]}}}'
        self.assertEqual(validate_llm_config("gemini-key", raw), (False, 1, 0))

    def test_malformed_json_is_rejected_even_if_gemini_exists(self):
        with self.assertRaisesRegex(ValueError, "not valid JSON"):
            validate_llm_config("gemini-key", "{bad json")

    def test_invalid_endpoint_is_rejected(self):
        raw = '{"provider":{"enabled":true,"baseURL":"file:///tmp","apiKey":"secret","models":["model"]}}'
        with self.assertRaisesRegex(ValueError, "invalid baseURL"):
            validate_llm_config("", raw)


if __name__ == "__main__":
    unittest.main()
