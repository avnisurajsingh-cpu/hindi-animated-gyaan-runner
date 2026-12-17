import json
import shutil
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from audio_pipeline import (
    audio_quality_check, generate_original_music_bed, mix_video_audio,
    plan_scene_effect, generate_original_sfx, scene_effect_categories,
)

class AudioPipelineTests(unittest.TestCase):
    def test_scene_planner_selects_one_licensed_relevant_effect(self):
        catalog = {"assets": [
            {"path": "sfx/notification.ogg", "license": "CC0", "commercial_use": True},
            {"path": "sfx/error_001.ogg", "license": "CC0", "commercial_use": True},
            {"path": "sfx/coin_pickup.ogg", "license": "UNVERIFIED"},
        ]}
        events = plan_scene_effect(
            {"narration": "मोबाइल पर नया notification आया", "visual_prompt": "phone"},
            catalog,
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["path"], "sfx/notification.ogg")
        self.assertEqual(events[0]["category"], "phone")

    def test_scene_planner_staggers_two_relevant_licensed_effects(self):
        catalog = {"assets": [
            {"path": "sfx/notification.ogg", "license": "CC0", "commercial_use": True},
            {"path": "sfx/error_001.ogg", "license": "CC0", "commercial_use": True},
        ]}
        events = plan_scene_effect(
            {"narration": "फोन पर धोखे का warning message आया", "visual_prompt": "phone scam alert"},
            catalog,
        )
        self.assertEqual(len(events), 2)
        self.assertEqual({event["category"] for event in events}, {"phone", "warning"})
        self.assertGreater(events[1]["offset_seconds"], events[0]["offset_seconds"])
        self.assertLessEqual(max(event["gain"] for event in events), 0.20)

    def test_scene_planner_skips_unverified_assets(self):
        catalog = {"assets": [
            {"path": "sfx/notification.ogg", "license": "UNVERIFIED"},
        ]}
        self.assertEqual(plan_scene_effect({"narration": "फोन पर मैसेज आया"}, catalog), [])

    def test_original_scene_effects_are_generated_without_external_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = generate_original_sfx("phone", Path(tmp) / "phone.wav")
            with wave.open(str(path), "rb") as audio:
                self.assertEqual(audio.getframerate(), 24000)
                self.assertEqual(audio.getnchannels(), 1)
                self.assertGreater(audio.getnframes(), 5000)
            self.assertEqual(
                scene_effect_categories({"narration": "फोन पर धोखे का संदेश आया"}),
                ["phone", "warning"],
            )

    def test_scene_planner_respects_zero_effects(self):
        self.assertEqual(plan_scene_effect({"narration": "फोन पर मैसेज"}, {"assets": []}, max_effects=0), [])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_original_music_bed_is_valid_and_non_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = generate_original_music_bed(Path(tmp) / "bed.wav", duration_seconds=16)
            with wave.open(str(path), "rb") as audio:
                self.assertEqual(audio.getframerate(), 22050)
                self.assertEqual(audio.getnchannels(), 1)
                self.assertEqual(audio.getnframes(), 16 * 22050)
            self.assertGreater(path.stat().st_size, 100000)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_voice_led_music_mix_produces_playable_video_and_passes_audio_qc(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            music = generate_original_music_bed(root / "music.wav", duration_seconds=16)
            output = root / "mixed.mp4"
            effect = root / "notification.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", "sine=frequency=880:duration=0.25", str(effect)],
                           check=True, capture_output=True)
            subprocess.run([
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", "color=c=black:s=320x240:r=30:d=3",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-shortest", str(source),
            ], check=True, capture_output=True)
            mix_video_audio(source, output, music_path=music, sfx_events=[
                {"path": str(effect), "offset_seconds": 0.8, "gain": 0.2}
            ])
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                "-of", "csv=p=0", str(output),
            ], check=True, capture_output=True, text=True).stdout
            self.assertIn("h264", probe)
            self.assertIn("aac", probe)
            report = audio_quality_check(output)
            self.assertTrue(report["passed"])
            self.assertEqual(report["sample_rate"], 48000)
            self.assertLessEqual(float(report["peak_volume_db"]), -3.0)

if __name__ == "__main__":
    unittest.main()
