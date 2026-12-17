import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import bot
import stickman_engine


class RenderIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_bot_render_wrapper_enforces_runtime_before_encoding(self):
        expected_video = Path("output/test_short.mp4")
        expected_sources = ["image_endpoint"]
        renderer = AsyncMock(return_value=(expected_video, expected_sources))

        with patch.object(stickman_engine, "render_video", renderer):
            result = await bot.render_video(
                {"title": "बजट", "scenes": [{"narration": "हिंदी"}]},
                "integration-test",
                "short",
                enforce_duration=True,
            )

        self.assertEqual(result, (expected_video, expected_sources))
        renderer.assert_awaited_once_with(
            project={"title": "बजट", "scenes": [{"narration": "हिंदी"}]},
            job_id="integration-test",
            mode="short",
            voice_generator=bot.generate_voice,
            work_dir=bot.WORK_DIR,
            output_dir=bot.OUTPUT_DIR,
            enforce_duration=True,
            artwork_provider=bot.fetch_scene_artwork,
            require_ai_artwork=True,
        )


if __name__ == "__main__":
    unittest.main()
