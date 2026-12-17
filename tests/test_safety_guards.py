import unittest
from unittest.mock import patch

import bot


class UploadSafetyGuardTests(unittest.TestCase):
    def test_public_upload_is_blocked_even_when_upload_switch_is_enabled(self):
        with patch.object(bot, "ENABLE_YOUTUBE_UPLOAD", True), \
             patch.object(bot, "YOUTUBE_PRIVACY", "public"):
            with self.assertRaisesRegex(RuntimeError, "blocked pending explicit user approval"):
                bot.upload_to_youtube("unused.mp4", {})

    def test_disabled_upload_still_blocks_before_any_youtube_call(self):
        with patch.object(bot, "ENABLE_YOUTUBE_UPLOAD", False), \
             patch.object(bot, "YOUTUBE_PRIVACY", "private"):
            with self.assertRaisesRegex(RuntimeError, "Upload disabled"):
                bot.upload_to_youtube("unused.mp4", {})


if __name__ == "__main__":
    unittest.main()
