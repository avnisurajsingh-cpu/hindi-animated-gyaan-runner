import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from stickman_engine import _captioned_artwork_frame, _draw_scene, composed_duration_seconds, render_video


class StickmanEngineTests(unittest.TestCase):
    def test_composed_duration_accounts_for_scene_transitions(self):
        self.assertAlmostEqual(composed_duration_seconds([10, 12, 8]), 29.64)
        with self.assertRaises(ValueError):
            composed_duration_seconds([])
        with self.assertRaises(ValueError):
            composed_duration_seconds([10, float("nan")])

    def test_production_duration_gate_rejects_short_timeline_before_encoding(self):
        async def fake_voice(text, path):
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                "-i", "sine=frequency=440:duration=1.2",
                "-codec:a", "libmp3lame", str(path)
            ], check=True, capture_output=True)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = {"scenes": [{"narration": "छोटी आवाज़"}]}
            with self.assertRaisesRegex(ValueError, "expected 35-70s"):
                asyncio.run(render_video(project, "too_short", "short", fake_voice,
                    root / "work", root / "output", enforce_duration=True))
            self.assertFalse((root / "output" / "too_short_short.mp4").exists())

    def test_production_long_duration_gate_rejects_short_timeline_before_encoding(self):
        async def fake_voice(text, path):
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                "-i", "sine=frequency=440:duration=1.2",
                "-codec:a", "libmp3lame", str(path)
            ], check=True, capture_output=True)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = {"scenes": [{"narration": "लंबे वीडियो का परीक्षण"} for _ in range(48)]}
            with self.assertRaisesRegex(ValueError, "expected 300-600s"):
                asyncio.run(render_video(project, "too_short_long", "long", fake_voice,
                    root / "work", root / "output", enforce_duration=True))
            self.assertFalse((root / "output" / "too_short_long_long.mp4").exists())

    def test_renderer_rejects_invalid_mode_before_creating_files(self):
        async def fake_voice(text, path):
            raise AssertionError("voice generation must not start")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "mode must be short or long"):
                asyncio.run(render_video({"scenes": [{"narration": "test"}]},
                    "badmode", "vertical", fake_voice, root / "work", root / "output"))
            self.assertFalse((root / "work").exists())

    def test_renderer_rejects_empty_or_malformed_scenes(self):
        async def fake_voice(text, path):
            raise AssertionError("voice generation must not start")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for project in ({"scenes": []}, {"scenes": [{}]}, {}):
                with self.subTest(project=project):
                    with self.assertRaises(ValueError):
                        asyncio.run(render_video(project, "invalid", "short",
                            fake_voice, root / "work", root / "output"))

    def test_hindi_caption_uses_bottom_safe_area_and_never_overlaps_character_feet(self):
        from PIL import Image

        width, height = 1080, 1920
        plate = Image.new("RGB", (width, height), (210, 210, 210))
        enlarged = plate.resize((width + 20, height + 20))
        frame = _captioned_artwork_frame(
            enlarged, "राहुल की तनख्वाह आते ही आधी रकम खर्च हो जाती थी।",
            0.45, 7.0, width, height, 0, None,
        )
        self.assertEqual(frame.shape, (height, width, 3))
        # The dedicated subtitle panel belongs below the character ground line.
        panel = frame[int(height * 0.91):int(height * 0.99), :, :]
        panel_pixels = np.all(
            np.abs(panel.astype(np.int16) - np.array((13, 21, 34))) < 5,
            axis=2,
        )
        self.assertGreater(int(panel_pixels.sum()), 1000)
        # No panel is painted over the character/scene area above the safe region.
        scene_area = frame[:int(height * 0.90), :, :]
        self.assertGreater(float(scene_area.mean()), 150.0)

    def test_hindi_caption_unbreakable_overwide_word_fails_instead_of_clipping(self):
        from PIL import Image

        width, height = 1080, 1920
        plate = Image.new("RGB", (width + 20, height + 20), (210, 210, 210))
        impossible_word = "अ" * 300
        with self.assertRaisesRegex(ValueError, "wider than the safe-area panel"):
            _captioned_artwork_frame(
                plate, impossible_word, 0.2, 4.0, width, height, 1, None,
            )

    def test_frames_are_animated_and_scene_specific(self):
        scene = {
            "narration": "रवि ने अपना खर्च समझने के लिए फोन खोला।",
            "visual_prompt": "A worried stickman checking a mobile phone",
            "badge": "खर्च का सच",
        }
        first = _draw_scene(scene, 0, 0.05, 1.0, 360, 640)
        later = _draw_scene(scene, 0, 0.75, 1.0, 360, 640)
        other = _draw_scene({
            "narration": "अब रवि बचत के सिक्के गिनता है।",
            "visual_prompt": "A happy stickman counting savings coins",
            "badge": "बचत की शुरुआत",
        }, 1, 0.05, 1.0, 360, 640)
        self.assertEqual(first.shape, (640, 360, 3))
        self.assertGreater(np.abs(first.astype(np.int16)-later.astype(np.int16)).sum(), 1000)
        self.assertGreater(np.abs(first.astype(np.int16)-other.astype(np.int16)).sum(), 10000)

    def test_production_visual_gate_rejects_missing_ai_artwork_provider(self):
        async def fake_voice(text, path):
            raise AssertionError("voice generation must not start when artwork is unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = {"scenes": [{
                "narration": "रवि ने बचत शुरू की।",
                "visual_prompt": "A stickman placing coins in a savings jar",
            }]}
            with self.assertRaisesRegex(RuntimeError, "no scene artwork provider"):
                asyncio.run(render_video(
                    project, "missing_artwork", "short", fake_voice,
                    root / "work", root / "output",
                    enforce_duration=True, require_ai_artwork=True,
                ))
            self.assertFalse((root / "output" / "missing_artwork_short.mp4").exists())

    def test_production_visual_gate_rejects_procedural_fallback(self):
        from PIL import Image

        async def fake_voice(text, path):
            raise AssertionError("voice generation must not start after fallback artwork")

        def fallback_provider(scene, index, width, height):
            return Image.new("RGB", (width, height), (230, 230, 230)), "fallback"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = {"scenes": [{
                "narration": "रवि ने बचत शुरू की।",
                "visual_prompt": "A stickman placing coins in a savings jar",
            }]}
            with self.assertRaisesRegex(RuntimeError, "AI scene artwork unavailable"):
                asyncio.run(render_video(
                    project, "fallback_artwork", "short", fake_voice,
                    root / "work", root / "output",
                    enforce_duration=True, artwork_provider=fallback_provider,
                    require_ai_artwork=True,
                ))
            self.assertFalse((root / "output" / "fallback_artwork_short.mp4").exists())

    def test_visual_qa_rejects_reused_scene_artwork(self):
        from PIL import Image

        async def fake_voice(text, path):
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                "-i", "sine=frequency=440:duration=1.2",
                "-codec:a", "libmp3lame", str(path)
            ], check=True, capture_output=True)

        reused = Image.new("RGB", (360, 640), (120, 150, 180))
        def repeated_provider(scene, index, width, height):
            return reused.copy(), "image_endpoint"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = {"scenes": [
                {"narration": "पहला दृश्य।", "visual_prompt": "First distinct shot"},
                {"narration": "दूसरा दृश्य।", "visual_prompt": "Second distinct shot"},
            ]}
            with self.assertRaisesRegex(RuntimeError, "duplicate artwork"):
                asyncio.run(render_video(
                    project, "duplicate_artwork", "short", fake_voice,
                    root / "work", root / "output",
                    artwork_provider=repeated_provider,
                ))
            self.assertFalse((root / "output" / "duplicate_artwork_short.mp4").exists())

    def test_renderer_creates_decodable_h264_aac_video(self):
        async def fake_voice(text, path):
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                "-i", "sine=frequency=440:duration=1.2",
                "-codec:a", "libmp3lame", str(path)
            ], check=True, capture_output=True)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = {
                "title": "खर्च का छोटा राज",
                "scenes": [{
                    "narration": "रवि हर महीने पैसे खत्म होने से परेशान था।",
                    "visual_prompt": "A worried stickman opens a wallet",
                    "badge": "कहाँ गए पैसे?",
                }]
            }
            from PIL import Image, ImageDraw

            def fake_artwork(scene, index, width, height):
                image = Image.new("RGB", (width, height), (238, 232, 215))
                draw = ImageDraw.Draw(image)
                draw.ellipse((width*.25, height*.18, width*.75, height*.68),
                             fill=(70, 135, 155), outline=(20, 25, 30), width=12)
                return image, "image_endpoint"

            video, sources = asyncio.run(render_video(
                project, "testjob", "short", fake_voice,
                root / "work", root / "output",
                artwork_provider=fake_artwork, require_ai_artwork=True,
            ))
            self.assertTrue(video.exists())
            self.assertTrue((root / "output" / "testjob_thumbnail.jpg").exists())
            self.assertEqual(sources, ["image_endpoint"])
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries",
                "stream=codec_name,width,height", "-of", "json", str(video)
            ], check=True, capture_output=True, text=True)
            self.assertIn('"codec_name": "h264"', probe.stdout)
            self.assertIn('"codec_name": "aac"', probe.stdout)
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-f", "null", "-"],
                           check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
