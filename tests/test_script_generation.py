import unittest
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from unittest.mock import patch

import bot


def make_payload(count):
    return {
        "title": "बजट की सही योजना",
        "description": "सामान्य वित्तीय शिक्षा।",
        "tags": ["बजट", "बचत"],
        "scenes": [
            {
                "narration": f"यह हिंदी दृश्य संख्या {index} है।",
                "visual_prompt": f"A person explaining finance scene {index}",
                "badge": f"SCENE {index}",
            }
            for index in range(count)
        ],
    }


class ScriptGenerationTests(unittest.TestCase):
    def test_short_requires_fourteen_valid_scenes(self):
        with patch.object(bot, "gemini_json", return_value=make_payload(14)):
            result = bot.generate_script({"topic": "बजट"}, "short")
        self.assertEqual(len(result["scenes"]), 14)
        self.assertTrue(all(scene["narration"] and scene["visual_prompt"] for scene in result["scenes"]))

    def test_long_requires_forty_eight_valid_scenes(self):
        with patch.object(bot, "gemini_json", return_value=make_payload(48)):
            result = bot.generate_script({"topic": "बचत"}, "long")
        self.assertEqual(len(result["scenes"]), 48)

    def test_short_uses_fallback_when_gemini_is_unavailable(self):
        with patch.object(bot, "gemini_json", side_effect=RuntimeError("HTTP 503")):
            result = bot.generate_script({"topic": "बजट बनाना"}, "short")
        self.assertEqual(len(result["scenes"]), 14)
        self.assertTrue(all(scene["narration"] and scene["visual_prompt"] for scene in result["scenes"]))
        word_count = sum(len(scene["narration"].split()) for scene in result["scenes"])
        self.assertGreaterEqual(word_count, 95)
        self.assertLessEqual(word_count, 135)
        self.assertIn("बजट", result["title"])

    def test_long_uses_fallback_when_gemini_is_unavailable(self):
        with patch.object(bot, "gemini_json", side_effect=RuntimeError("HTTP 429")):
            result = bot.generate_script({"topic": "बचत की योजना"}, "long")
        self.assertEqual(len(result["scenes"]), 48)
        self.assertTrue(all(scene["narration"] and scene["visual_prompt"] for scene in result["scenes"]))
        word_count = sum(len(scene["narration"].split()) for scene in result["scenes"])
        self.assertGreaterEqual(word_count, 780)
        self.assertLessEqual(word_count, 950)


    def test_long_fallback_visual_prompts_are_unique_across_all_48_scenes(self):
        script = bot._fallback_script({"topic": "बचत की योजना"}, "long")
        prompts = [scene["visual_prompt"] for scene in script["scenes"]]
        self.assertEqual(len(prompts), 48)
        self.assertEqual(len(set(prompts)), 48)

    def test_short_fallback_visual_prompts_are_unique_across_all_14_scenes(self):
        script = bot._fallback_script({"topic": "बजट बनाना"}, "short")
        prompts = [scene["visual_prompt"] for scene in script["scenes"]]
        self.assertEqual(len(prompts), 14)
        self.assertEqual(len(set(prompts)), 14)

    def test_topic_uses_seed_fallback_when_gemini_api_key_is_missing(self):
        with patch.object(bot, "GEMINI_API_KEY", ""):
            result = bot.choose_topic()
        self.assertTrue(result["topic"])
        self.assertEqual(result["audience"], "Hindi viewers")

    @unittest.skipUnless(shutil.which("espeak-ng") or shutil.which("espeak"),
                         "Hindi eSpeak is not installed")
    def test_long_fallback_offline_voice_meets_five_minute_floor(self):
        script = bot._fallback_script({"topic": "बचत की योजना"}, "long")
        espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        durations = []
        with tempfile.TemporaryDirectory() as directory:
            for index, scene in enumerate(script["scenes"]):
                audio_path = Path(directory) / f"scene_{index:02d}.wav"
                subprocess.run(
                    [espeak, "-v", "hi", "-s", "145", "-w",
                     str(audio_path), scene["narration"]],
                    check=True, capture_output=True,
                )
                with wave.open(str(audio_path), "rb") as audio:
                    durations.append(audio.getnframes() / audio.getframerate())

        timeline = sum(durations) - 0.18 * (len(durations) - 1)
        self.assertGreaterEqual(
            timeline, 300.0,
            f"Offline Hindi long fallback is only {timeline:.1f}s",
        )
        self.assertLessEqual(timeline, 600.0)


    def test_script_uses_fallback_when_gemini_api_key_is_missing(self):
        with patch.object(bot, "GEMINI_API_KEY", ""):
            result = bot.generate_script({"topic": "बजट बनाना"}, "short")
        self.assertEqual(len(result["scenes"]), 14)
        self.assertTrue(all(scene["narration"] and scene["visual_prompt"] for scene in result["scenes"]))

    def test_rejects_wrong_scene_count(self):
        with patch.object(bot, "gemini_json", return_value=make_payload(13)):
            with self.assertRaisesRegex(RuntimeError, "exactly 14"):
                bot.generate_script({"topic": "बजट"}, "short")

    def test_rejects_invalid_video_mode(self):
        with self.assertRaisesRegex(ValueError, "mode must be"):
            bot.generate_script({"topic": "बजट"}, "square")


if __name__ == "__main__":
    unittest.main()
