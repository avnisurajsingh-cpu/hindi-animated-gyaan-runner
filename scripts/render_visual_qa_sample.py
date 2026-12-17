"""Render a real, deterministic stickman sample for visual QA in CI."""
import asyncio
import shutil
import subprocess
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw
import numpy as np
from moviepy.editor import VideoFileClip
import stickman_engine
import bot

OUT = ROOT / "visual-qa"
WORK = ROOT / "visual-qa-work"
OUT.mkdir(exist_ok=True)
WORK.mkdir(exist_ok=True)

SCENES = [
    {"narration": "राहुल की तनख्वाह आते ही आधी रकम खर्च हो जाती थी। किराया, राशन और छोटे-छोटे ऑनलाइन भुगतान मिलकर उसकी बचत खत्म कर देते थे। महीने के आखिरी दिनों में उसे अक्सर उधार लेना पड़ता था।", "visual_prompt": "salary wallet spending", "badge": "SALARY DAY"},
    {"narration": "एक दिन मोबाइल पर बड़ा कैशबैक ऑफर चमका। विज्ञापन में तुरंत खरीदने का दबाव था और राहुल ने सोचा कि अभी खरीदने से पैसे बचेंगे। उसने ऑफर की शर्तें और असली कीमत जाँची ही नहीं।", "visual_prompt": "phone cashback offer", "badge": "TEMPTATION"},
    {"narration": "उसने बिना सोचे क्रेडिट कार्ड से खरीदारी कर ली। उसे लगा कि बिल बाद में देख लेगा, लेकिन कई छोटी खरीदारी जुड़कर बड़ी रकम बन गई। कार्ड की लिमिट उपलब्ध होना, अतिरिक्त आमदनी होने जैसा बिल्कुल नहीं है।", "visual_prompt": "credit card shopping", "badge": "CARD TRAP"},
    {"narration": "बिल आया तो ब्याज और फीस ने बजट बिगाड़ दिया। न्यूनतम भुगतान करने से बाकी रकम पर ब्याज लगता रहा और देर से भुगतान की फीस भी जुड़ गई। अब उसे समझ आया कि कार्ड का इस्तेमाल सोच-समझकर करना जरूरी है।", "visual_prompt": "credit card bill bank", "badge": "THE BILL"},
    {"narration": "राहुल ने खर्च लिखे और जरूरी चीजें अलग कीं। उसने किराया, राशन और बिल पहले तय किए, गैरजरूरी खरीदारी रोक दी और हर हफ्ते खर्च की समीक्षा शुरू की। साथ ही उसने भुगतान की तारीख कैलेंडर में दर्ज कर ली।", "visual_prompt": "budget notebook coins", "badge": "THE PLAN"},
    {"narration": "अगले महीने उसने पूरा बिल समय पर चुका दिया। उसने हर खरीदारी से पहले बजट देखा और कैशबैक के लालच में खर्च नहीं किया। सीख साफ थी: क्रेडिट कार्ड सुविधा है, मुफ्त पैसा नहीं; पूरी रकम समय पर चुकाना सबसे बेहतर आदत है।", "visual_prompt": "paid bill savings", "badge": "SMART MOVE"},
]

async def main():
    project = {"title": "क्रेडिट कार्ड का जाल और बजट की सीख", "scenes": SCENES}
    video, sources = await stickman_engine.render_video(
        project, "stickman-visual-qa", "short", bot.generate_voice, WORK, OUT,
        artwork_provider=bot.fetch_scene_artwork, require_ai_artwork=True,
    )
    thumbnail = bot.create_thumbnail(video, project["title"], "short", "visual-qa")
    thumbnail_image = Image.open(thumbnail)
    assert thumbnail_image.size == (1280, 720), thumbnail_image.size
    print(f"VISUAL_QA_THUMBNAIL={thumbnail}")
    print("VISUAL_QA_THUMBNAIL_DIMENSIONS=1280x720 PASS")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_name,width,height", "-of", "json", str(video)],
        check=True, capture_output=True, text=True
    )
    import json
    metadata = json.loads(probe.stdout)
    streams = metadata["streams"]
    v = next(s for s in streams if s.get("codec_name") == "h264")
    a = next(s for s in streams if s.get("codec_name") == "aac")
    assert (v["width"], v["height"]) == (1080, 1920), v
    qc = bot.ffprobe_check(video)
    bot.validate_video_duration(qc, "short")
    bot.validate_video_profile(qc, "short")
    assert 35 <= qc["duration_seconds"] <= 70, qc
    print("VISUAL_QA_PRODUCTION_SHORT_DURATION=" + str(qc["duration_seconds"]) + "s PASS")
    assert a["codec_name"] == "aac"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-f", "null", "-"],
                   check=True, capture_output=True)
    # Extract six evenly spaced frames and assemble a contact sheet for inspection.
    frames = []
    with VideoFileClip(str(video)) as clip:
        # Prove that the renderer moves within a single shot, not only between scenes.
        motion_a = clip.get_frame(0.45).astype(np.int16)
        motion_b = clip.get_frame(1.45).astype(np.int16)
        motion_delta = float(np.mean(np.abs(motion_a - motion_b)))
        assert motion_delta > 0.35, f"Insufficient within-scene animation: {motion_delta:.3f}"
        print(f"VISUAL_QA_WITHIN_SCENE_MOTION_DELTA={motion_delta:.3f}")
        for i in range(6):
            # Sample one point from each sixth of the complete timeline; the previous
            # fixed 2.8s spacing inspected only the opening two shots.
            t = min(clip.duration - 0.05, (i + 0.5) * clip.duration / 6.0)
            frame_path = OUT / f"frame_{i+1}.jpg"
            clip.save_frame(str(frame_path), t=t)
            full_frame = np.asarray(Image.open(frame_path).convert("RGB"))
            subtitle_band = full_frame[int(full_frame.shape[0] * 0.91):int(full_frame.shape[0] * 0.99)]
            panel_pixels = np.all(
                np.abs(subtitle_band.astype(np.int16) - np.array((13, 21, 34))) < 35,
                axis=2,
            )
            panel_pixel_count = int(panel_pixels.sum())
            assert panel_pixel_count > 1000, (
                f"Hindi subtitle safe-area panel missing in sampled scene {i+1}: "
                f"only {panel_pixel_count} dark panel pixels"
            )
            im = Image.open(frame_path).convert("RGB")
            im.thumbnail((270, 480))
            frames.append(im.copy())
    print("VISUAL_QA_HINDI_CAPTION_SAFE_AREA=PASS")
    print("VISUAL_QA_SCENE_COVERAGE=6_OF_6_SHOTS")
    sheet = Image.new("RGB", (270 * 3, 480 * 2), (12, 18, 28))
    draw = ImageDraw.Draw(sheet)
    for i, im in enumerate(frames):
        x, y = (i % 3) * 270, (i // 3) * 480
        sheet.paste(im, (x, y))
        draw.rectangle((x, y, x+269, y+479), outline=(235, 235, 235), width=2)
    sheet.save(OUT / "contact-sheet.jpg", quality=92)
    print(f"VISUAL_QA_VIDEO={video}")
    print(f"VISUAL_QA_DURATION={metadata['format']['duration']}")
    print(f"VISUAL_QA_SOURCES={sources}")
    print("VISUAL_QA_H264_AAC_DECODE=PASS")
    print("VISUAL_QA_WITHIN_SCENE_MOTION=PASS")

if __name__ == "__main__":
    asyncio.run(main())
