import unittest
import numpy as np
from PIL import Image
from illustrated_scene import render_illustrated_scene, render_character_overlay
from stickman_engine import _font


def font_fn(size, bold=False, text=""):
    return _font(size, bold, text)


class IllustratedSceneTests(unittest.TestCase):
    def test_scene_renders_full_frame_with_separate_sky_and_ground(self):
        frame = render_illustrated_scene(
            {"narration": "राहुल घर में अपना बजट बनाता है", "visual_prompt": "home budget desk", "badge": "BUDGET PLAN"},
            0, 0.4, 4.0, 360, 640, font_fn
        )
        self.assertEqual(frame.shape, (640, 360, 3))
        # Upper sky and lower ground must be visibly different, not a flat gradient-only card.
        upper = frame[40:180, 20:340].mean(axis=(0, 1))
        lower = frame[430:570, 20:340].mean(axis=(0, 1))
        self.assertGreater(float(np.linalg.norm(upper-lower)), 20.0)

    def test_finance_scene_types_change_environment_composition(self):
        common = {"narration": "राहुल पैसे देखता है"}
        home = render_illustrated_scene({**common, "visual_prompt": "home living room"}, 0, .2, 3, 360, 640, font_fn)
        bank = render_illustrated_scene({**common, "visual_prompt": "bank loan counter"}, 0, .2, 3, 360, 640, font_fn)
        self.assertGreater(float(np.mean(np.abs(home.astype(np.int16)-bank.astype(np.int16)))), 2.0)

    def test_character_overlay_is_transparent_and_animates_between_frames(self):
        scene = {
            "narration": "रवि रास्ते पर आगे चल रहा है",
            "visual_prompt": "street with a savings goal",
        }
        first = render_character_overlay(scene, 0, 0.05, 1.0, 360, 640)
        later = render_character_overlay(scene, 0, 0.75, 1.0, 360, 640)
        self.assertEqual(first.mode, "RGBA")
        self.assertEqual(first.size, (360, 640))
        first_array = np.asarray(first)
        later_array = np.asarray(later)
        self.assertGreater(int(first_array[:, :, 3].sum()), 10000)
        self.assertGreater(
            int(np.abs(first_array.astype(np.int16) - later_array.astype(np.int16)).sum()),
            1000,
        )
        # Background remains transparent so the same character layer can composite over AI art.
        self.assertEqual(int(first_array[0, 0, 3]), 0)

    def test_each_character_action_has_continuous_pose_motion(self):
        samples = [
            ("रवि आगे चल रहा है", "street"),
            ("मोबाइल पर ओटीपी देख रहा है", "phone"),
            ("बजट की योजना सोच रहा है", "home"),
            ("बचत करके जीत का जश्न मना रहा है", "bank"),
            ("दोस्त से बात कर रहा है", "home"),
        ]
        for narration, visual_prompt in samples:
            with self.subTest(narration=narration):
                scene = {"narration": narration, "visual_prompt": visual_prompt}
                a = np.asarray(render_character_overlay(scene, 0, 0.13, 2.0, 360, 640))
                b = np.asarray(render_character_overlay(scene, 0, 0.47, 2.0, 360, 640))
                # Nontrivial pixel change proves body/limb pose changes, not camera-only motion.
                self.assertGreater(int(np.abs(a.astype(np.int16)-b.astype(np.int16)).sum()), 1500)

    def test_phone_prop_and_warning_accents_animate_with_scene_action(self):
        scene = {
            "narration": "मोबाइल पर धोखे वाला ओटीपी मैसेज आया",
            "visual_prompt": "phone scam warning",
        }
        first = np.asarray(render_character_overlay(scene, 0, 0.12, 2.0, 360, 640))
        later = np.asarray(render_character_overlay(scene, 0, 0.38, 2.0, 360, 640))
        # The scene must change through prop vibration and warning accents as well
        # as the articulated figure; a camera-only difference is not sufficient.
        self.assertGreater(
            int(np.abs(first.astype(np.int16) - later.astype(np.int16)).sum()),
            2500,
        )
        self.assertEqual(first.shape, (640, 360, 4))
        self.assertGreater(int(first[:, :, 3].sum()), 10000)

    def test_character_torso_is_line_based_not_filled_puppet_body(self):
        frame = np.asarray(render_character_overlay(
            {"narration": "रवि अपने दोस्त से बात कर रहा है", "visual_prompt": "home"},
            0, 0.31, 2.0, 360, 640
        ).convert("RGB"))
        # Lead character uses a narrow continuous shirt-coloured torso stroke.
        # A broad filled torso would occupy a much larger fraction of this region.
        x = int(360 * 0.35)
        ground = int(640 * 0.875)
        scale = min(360, 640) * 0.245
        x1, x2 = max(0, x-10), min(360, x+11)
        y1, y2 = int(ground-scale*1.30), int(ground-scale*0.67)
        region = frame[y1:y2, x1:x2]
        shirt_pixels = np.all(region == np.array((65, 104, 133)), axis=2)
        self.assertLess(float(shirt_pixels.mean()), 0.45)

    def test_frame_has_hand_drawn_palette_and_ground_contact(self):
        frame = render_illustrated_scene(
            {"narration": "मोबाइल पर धोखे वाला मैसेज आया", "visual_prompt": "phone scam", "badge": "SCAM ALERT"},
            1, .8, 4.0, 360, 640, font_fn
        )
        # Captions are now a separate renderer layer, so the fallback art itself has a smaller palette.
        self.assertGreater(len(np.unique(frame.reshape(-1, 3), axis=0)), 30)
        self.assertGreater(int(frame[560:610].std()), 5)


if __name__ == "__main__":
    unittest.main()
