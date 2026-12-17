import unittest
from unittest.mock import patch

from scripts.check_freellm_live import verify_live_provider


class FreeLLMLiveCheckTests(unittest.TestCase):
    def test_live_check_accepts_expected_health_json(self):
        with patch("scripts.check_freellm_live.freellm_json", return_value={"health": "ok"}):
            self.assertEqual(verify_live_provider(), {"health": "ok"})

    def test_live_check_rejects_unexpected_response(self):
        with patch("scripts.check_freellm_live.freellm_json", return_value={"status": "ok"}):
            with self.assertRaisesRegex(RuntimeError, "expected health JSON"):
                verify_live_provider()


if __name__ == "__main__":
    unittest.main()
