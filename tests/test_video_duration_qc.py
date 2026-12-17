import unittest

from bot import validate_video_duration, validate_video_profile


class VideoDurationQCTests(unittest.TestCase):
    def test_accepts_short_runtime(self):
        media = {"duration_seconds": 52.4}
        self.assertIs(validate_video_duration(media, "short"), media)

    def test_rejects_short_outside_runtime(self):
        with self.assertRaisesRegex(RuntimeError, "outside"):
            validate_video_duration({"duration_seconds": 24.0}, "short")

    def test_accepts_long_runtime(self):
        media = {"duration_seconds": 420.0}
        self.assertIs(validate_video_duration(media, "long"), media)

    def test_rejects_long_outside_runtime(self):
        with self.assertRaisesRegex(RuntimeError, "outside"):
            validate_video_duration({"duration_seconds": 210.0}, "long")

    def test_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            validate_video_duration({"duration_seconds": 60.0}, "square")

    def test_accepts_correct_short_video_profile(self):
        media = {
            "width": 1080, "height": 1920, "fps": "30/1",
            "audio_codec": "aac", "pixel_format": "yuv420p",
        }
        self.assertIs(validate_video_profile(media, "short"), media)

    def test_accepts_correct_long_video_profile(self):
        media = {
            "width": 1920, "height": 1080, "fps": "30/1",
            "audio_codec": "aac", "pixel_format": "yuv420p",
        }
        self.assertIs(validate_video_profile(media, "long"), media)

    def test_rejects_wrong_resolution(self):
        media = {
            "width": 720, "height": 1280, "fps": "30/1",
            "audio_codec": "aac", "pixel_format": "yuv420p",
        }
        with self.assertRaisesRegex(RuntimeError, "resolution"):
            validate_video_profile(media, "short")

    def test_rejects_wrong_frame_rate(self):
        media = {
            "width": 1080, "height": 1920, "fps": "24/1",
            "audio_codec": "aac", "pixel_format": "yuv420p",
        }
        with self.assertRaisesRegex(RuntimeError, "fps"):
            validate_video_profile(media, "short")

    def test_rejects_missing_audio_codec(self):
        media = {
            "width": 1080, "height": 1920, "fps": "30/1",
            "audio_codec": "mp3", "pixel_format": "yuv420p",
        }
        with self.assertRaisesRegex(RuntimeError, "AAC"):
            validate_video_profile(media, "short")


if __name__ == "__main__":
    unittest.main()
