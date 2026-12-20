"""Procedural 2D stickman animation renderer.

Creates animated characters with articulated limbs, facial expressions, scene-specific
finance props, camera movement and timed Hindi word-group captions. No slideshow
or static-image fallback is used by this renderer.
"""
import json
import logging
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from moviepy.editor import AudioFileClip, VideoClip, concatenate_videoclips
from audio_pipeline import (AUDIO_ROOT, MUSIC_ROOT, SFX_ROOT, build_audio_catalog, mix_video_audio, plan_scene_effect, generate_original_music_bed, audio_quality_check, scene_effect_categories, generate_original_sfx)

log = logging.getLogger(__name__)

FPS = 30
PALETTES = [
    ((12, 22, 43), (24, 62, 83), (255, 190, 65)),
    ((20, 30, 49), (41, 55, 82), (80, 220, 180)),
    ((35, 23, 48), (70, 42, 75), (255, 145, 85)),
    ((13, 38, 44), (28, 76, 75), (110, 185, 255)),
    ((39, 30, 22), (78, 59, 37), (255, 205, 95)),
]
WHITE = (248, 249, 252)
INK = (13, 19, 29)


def _font(size, bold=False, text=""):
    # Noto Devanagari is ideal for Hindi but some packaged builds omit Latin
    # glyphs. Select DejaVu for Latin-only labels to prevent tofu squares.
    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in str(text))
    if has_devanagari:
        candidates = [
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf" if bold else
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf" if bold else
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _kind(scene):
    s = (scene.get("visual_prompt", "") + " " + scene.get("narration", "")).lower()
    groups = [
        ("phone", ("phone", "mobile", "scam", "fraud", "otp", "फोन", "ठगी", "मैसेज")),
        ("card", ("credit card", "debit card", "card", "emi", "क्रेडिट", "कार्ड")),
        ("chart", ("chart", "growth", "investment", "compound", "return", "निवेश", "ब्याज", "बढ़")),
        ("bank", ("bank", "loan", "insurance", "बैंक", "लोन", "बीमा", "कर्ज")),
        ("home", ("rent", "house", "घर", "किराया", "मकान")),
        ("coins", ("save", "saving", "budget", "wallet", "salary", "बचत", "बजट", "तनख्वाह", "पैसे")),
    ]
    for name, words in groups:
        if any(w in s for w in words):
            return name
    return "coins"


def _mood(scene):
    s = scene.get("narration", "").lower()
    if any(w in s for w in ("क्यों", "धोखा", "गलती", "नुकसान", "फंस", "scam", "risk", "problem")):
        return "shock"
    if any(w in s for w in ("सोच", "समझ", "योजना", "पहले", "plan", "कैसे")):
        return "think"
    if any(w in s for w in ("जीत", "बचत", "फायदा", "सही", "हल", "समाधान")):
        return "happy"
    return "talk"


def _rounded(draw, box, radius, fill, outline=None, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _draw_person(draw, x, y, scale, t, action, mood, color, facing=1):
    """Draw a fully articulated stick figure; joint angles change continuously."""
    u = scale
    phase = t * 7.0
    walk = math.sin(phase) if action == "walk" else math.sin(phase) * .10
    bounce = abs(math.sin(phase * .5)) * u * .035 if action == "walk" else math.sin(phase) * u * .012
    head = (x + math.sin(phase*.5)*u*.018, y - u * 1.48 + bounce)
    r = u * .28
    lw = max(3, int(u * .075))
    skin = (255, 222, 185)
    draw.ellipse((head[0]-r, head[1]-r, head[0]+r, head[1]+r),
                 fill=skin, outline=color, width=lw)
    # Eyes and brows communicate the line's emotion.
    eye_y = head[1] - u * .025
    if mood == "shock":
        er = max(2, int(u*.035))
        for ex in (head[0]-u*.095, head[0]+u*.095):
            draw.ellipse((ex-er, eye_y-er, ex+er, eye_y+er), fill=INK)
        draw.ellipse((head[0]-u*.045, head[1]+u*.10,
                      head[0]+u*.045, head[1]+u*.20), outline=INK, width=max(2,lw//2))
        for side in (-1, 1):
            draw.line((head[0]+side*u*.06, head[1]-u*.14,
                       head[0]+side*u*.13, head[1]-u*.19), fill=INK, width=max(2,lw//2))
    elif mood == "think":
        draw.ellipse((head[0]-u*.12, eye_y, head[0]-u*.07, eye_y+u*.05), fill=INK)
        draw.ellipse((head[0]+u*.06, eye_y-u*.015, head[0]+u*.11, eye_y+u*.035), fill=INK)
        draw.arc((head[0]-u*.06, head[1]+u*.07, head[0]+u*.11, head[1]+u*.19),
                 190, 310, fill=INK, width=max(2,lw//2))
    else:
        draw.ellipse((head[0]-u*.12, eye_y, head[0]-u*.07, eye_y+u*.05), fill=INK)
        draw.ellipse((head[0]+u*.06, eye_y, head[0]+u*.11, eye_y+u*.05), fill=INK)
        if mood == "happy":
            draw.arc((head[0]-u*.12, head[1]+u*.02, head[0]+u*.12, head[1]+u*.20),
                     5, 175, fill=INK, width=max(2,lw//2))
        else:
            draw.arc((head[0]-u*.10, head[1]+u*.06, head[0]+u*.10, head[1]+u*.17),
                     10, 170, fill=INK, width=max(2,lw//2))
    neck = (x, y-u*1.16+bounce)
    hip = (x, y-u*.22+bounce)
    shoulder_l = (x-u*.24, neck[1]+u*.08)
    shoulder_r = (x+u*.24, neck[1]+u*.08)
    # A different meaningful gesture for each scene/action.
    if action == "point":
        arm1 = (x-facing*u*(.48+.10*math.sin(phase)), neck[1]+u*(.48+.06*math.cos(phase)))
        arm2 = (x+facing*u*.82, neck[1]-u*.10 + math.sin(phase)*u*.16)
    elif action == "phone":
        arm1 = (x-facing*u*.48, neck[1]+u*.50)
        arm2 = (x+facing*u*.38, neck[1]+u*.28)
    elif action == "think":
        arm1 = (x-facing*u*.48, neck[1]+u*.50)
        arm2 = (x+facing*u*.20, neck[1]-u*.20)
    elif action == "celebrate":
        arm1 = (x-facing*u*.60, neck[1]-u*.42+math.sin(phase)*u*.05)
        arm2 = (x+facing*u*.60, neck[1]-u*.42-math.sin(phase)*u*.05)
    elif action == "walk":
        arm1 = (x-facing*u*(.36+walk*.28), neck[1]+u*(.42+walk*.12))
        arm2 = (x+facing*u*(.36-walk*.28), neck[1]+u*(.42-walk*.12))
    else:
        arm1 = (x-facing*u*(.48+.20*math.sin(phase)), neck[1]+u*(.40+.12*math.cos(phase)))
        arm2 = (x+facing*u*(.48-.20*math.sin(phase)), neck[1]+u*(.40-.12*math.cos(phase)))
    for a,b in ((shoulder_l,arm1),(shoulder_r,arm2)):
        draw.line((a,b), fill=color, width=lw)
        draw.ellipse((b[0]-lw*.55,b[1]-lw*.55,b[0]+lw*.55,b[1]+lw*.55), fill=skin, outline=color, width=2)
    draw.line((neck, hip), fill=color, width=lw+1)
    # Articulated legs; walking uses opposite-phase strides.
    if action == "walk":
        leg_a = (hip[0]-u*(.30+walk*.28), hip[1]+u*(.65+abs(walk)*.08))
        leg_b = (hip[0]+u*(.30-walk*.28), hip[1]+u*(.65-abs(walk)*.08))
    else:
        leg_a = (hip[0]-u*.34, hip[1]+u*.78+math.sin(phase)*u*.025)
        leg_b = (hip[0]+u*.34, hip[1]+u*.78-math.sin(phase)*u*.025)
    for foot in (leg_a, leg_b):
        draw.line((hip, foot), fill=color, width=lw)
        draw.line((foot, (foot[0]+u*.13*facing, foot[1]+u*.025)), fill=color, width=lw+1)
    return head


def _draw_prop(draw, kind, x, y, u, accent, t):
    pulse = 1 + .025*math.sin(t*4)
    if kind == "phone":
        w,h=u*.42*pulse,u*.72*pulse
        _rounded(draw,(x-w/2,y-h/2,x+w/2,y+h/2),int(u*.07),(13,22,35),accent,max(3,int(u*.035)))
        draw.line((x-w*.25,y-h*.18,x+w*.25,y-h*.18),fill=(255,100,95),width=max(3,int(u*.045)))
        draw.ellipse((x-u*.035,y+h*.32,x+u*.035,y+h*.39),fill=accent)
    elif kind == "card":
        w,h=u*.9,u*.56
        _rounded(draw,(x-w/2,y-h/2,x+w/2,y+h/2),int(u*.08),(39,83,133),accent,max(3,int(u*.035)))
        draw.rectangle((x-w/2,y-h*.18,x+w/2,y+h*.02),fill=accent)
        draw.rounded_rectangle((x-w*.35,y+h*.16,x-w*.08,y+h*.28),radius=5,fill=(245,211,133))
    elif kind == "chart":
        left,right=x-u*.55,x+u*.55
        top,bottom=y-u*.45,y+u*.38
        draw.line((left,top,left,bottom,right,bottom),fill=WHITE,width=max(3,int(u*.025)))
        pts=[(left+u*.10,bottom-u*.10),(left+u*.35,bottom-u*.28),(left+u*.58,bottom-u*.23),(right-u*.05,top+u*.04)]
        draw.line(pts,fill=accent,width=max(5,int(u*.05)))
        draw.polygon((pts[-1],(pts[-1][0]-u*.18,pts[-1][1]+u*.03),(pts[-1][0]-u*.03,pts[-1][1]+u*.18)),fill=accent)
    elif kind == "bank":
        roof=[(x-u*.55,y-u*.20),(x,y-u*.62),(x+u*.55,y-u*.20)]
        draw.polygon(roof,fill=accent)
        draw.rectangle((x-u*.48,y-u*.18,x+u*.48,y+u*.42),fill=(48,74,102))
        for dx in (-.30,-.10,.10,.30):
            draw.rounded_rectangle((x+u*dx-u*.035,y-u*.12,x+u*dx+u*.035,y+u*.36),radius=4,fill=WHITE)
    elif kind == "home":
        draw.polygon(((x-u*.55,y-u*.05),(x,y-u*.52),(x+u*.55,y-u*.05)),fill=accent)
        draw.rectangle((x-u*.43,y-u*.05,x+u*.43,y+u*.43),fill=(70,85,110))
        draw.rectangle((x-u*.10,y+u*.16,x+u*.10,y+u*.43),fill=(20,31,48))
    else:
        for i, height in enumerate((.22,.36,.50)):
            xx=x-u*.38+i*u*.38
            yy=y+u*.34-u*height
            draw.ellipse((xx-u*.12,yy-u*.05,xx+u*.12,yy+u*.05),fill=accent,outline=(150,105,30),width=2)
            draw.rectangle((xx-u*.12,yy,xx+u*.12,y+u*.34),fill=(220,166,55))
            draw.ellipse((xx-u*.12,y+u*.29,xx+u*.12,y+u*.39),fill=(255,208,83),outline=(150,105,30),width=2)


def composed_duration_seconds(scene_durations, transition_seconds=0.18):
    """Return final timeline duration after overlapping adjacent scene transitions."""
    durations = [float(value) for value in scene_durations]
    if not durations or any(not math.isfinite(value) or value <= 0 for value in durations):
        raise ValueError("scene durations must be a non-empty list of positive finite values")
    if not math.isfinite(float(transition_seconds)) or transition_seconds < 0:
        raise ValueError("transition_seconds must be a non-negative finite value")
    return sum(durations) - float(transition_seconds) * (len(durations) - 1)


def _draw_scene(scene, index, t, duration, width, height, include_characters=True):
    """Render a detailed illustrated scene with optional separately animated characters."""
    from illustrated_scene import render_illustrated_scene
    return render_illustrated_scene(
        scene, index, t, duration, width, height, _font,
        include_characters=include_characters,
    )


def _artwork_signature(image):
    """Small RGB signature used to reject repeated scene artwork before approval."""
    sample = ImageOps.fit(image.convert("RGB"), (48, 48), method=Image.Resampling.BILINEAR)
    return np.asarray(sample, dtype=np.int16)


def _prepare_camera_artwork(image, width, height):
    """Fit and pre-render a small overscan once per shot, not once per video frame."""
    base = ImageOps.fit(image.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)
    return base.resize(
        (int(width * 1.055), int(height * 1.055)),
        Image.Resampling.LANCZOS,
    )


def _caption_lines(draw, text, font, max_width, stroke_width=0):
    """Wrap Hindi caption text on word boundaries without clipping glyphs."""
    words = str(text).split()
    if not words:
        return []
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        box = draw.textbbox((0, 0), candidate, font=font, stroke_width=stroke_width)
        if current and box[2] - box[0] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _captioned_artwork_frame(enlarged, narration, t, duration, width, height, scene_index, scene=None):
    """Apply camera motion and semantic Hindi caption beats in a safe area."""
    """Apply camera motion and a legible, isolated Hindi subtitle safe-area panel."""
    progress = min(1.0, max(0.0, float(t) / max(0.01, duration)))
    max_x, max_y = enlarged.width - width, enlarged.height - height
    direction = -1 if scene_index % 2 else 1
    pan_x = int(max_x * (0.5 + direction * 0.22 * (progress - 0.5)))
    pan_y = int(max_y * (0.5 + 0.18 * math.sin(progress * math.pi + scene_index)))
    frame = enlarged.crop((pan_x, pan_y, pan_x + width, pan_y + height))
    if scene is not None:
        from illustrated_scene import render_character_overlay
        character_layer = render_character_overlay(scene, scene_index, t, duration, width, height)
        frame = Image.alpha_composite(frame.convert("RGBA"), character_layer).convert("RGB")

    words = str(narration).split()
    if words:
        beats = scene.get("captions_2_to_4_words") if isinstance(scene, dict) else None
        if beats:
            beats = [str(x).strip() for x in beats if str(x).strip()]
            if not beats or any(not 2 <= len(x.split()) <= 4 for x in beats):
                raise ValueError("Parable captions must contain 2-4 words per beat")
            active = min(len(beats) - 1, int(progress * len(beats)))
            caption = beats[active]
        else:
            # Legacy profile: retain grouped narration captions.
            group_size = 2
            groups = max(1, math.ceil(len(words) / group_size))
            active = min(groups - 1, int(progress * groups))
            caption = " ".join(words[active * group_size:(active + 1) * group_size])
        draw = ImageDraw.Draw(frame)
        font_size = max(18, int(min(width, height) * 0.050))
        max_text_width = int(width * 0.86)
        stroke = max(1, int(min(width, height) * 0.0015))
        font = _font(font_size, True, caption)
        lines = _caption_lines(draw, caption, font, max_text_width, stroke)
        while len(lines) > 2 and font_size > 30:
            font_size -= 2
            font = _font(font_size, True, caption)
            lines = _caption_lines(draw, caption, font, max_text_width, stroke)
        while (len(lines) > 2 or any(
            (draw.textbbox((0, 0), line, font=font, stroke_width=stroke)[2]
             - draw.textbbox((0, 0), line, font=font, stroke_width=stroke)[0]) > max_text_width
            for line in lines
        )) and font_size > 24:
            font_size -= 2
            font = _font(font_size, True, caption)
            lines = _caption_lines(draw, caption, font, max_text_width, stroke)
        if len(lines) > 2:
            raise ValueError("Hindi caption cannot fit into the two-line safe-area layout")
        line_boxes = [draw.textbbox((0, 0), line, font=font, stroke_width=stroke) for line in lines]
        if any((box[2] - box[0]) > max_text_width for box in line_boxes):
            raise ValueError("Hindi caption contains a token wider than the safe-area panel")
        line_heights = [max(1, box[3] - box[1]) for box in line_boxes]
        line_widths = [max(1, box[2] - box[0]) for box in line_boxes]
        gap = max(4, int(font_size * 0.12))
        text_height = sum(line_heights) + gap * max(0, len(lines) - 1)
        pad_x = max(22, int(width * 0.035))
        pad_y = max(6, int(height * 0.012))
        panel_width = min(width - 2 * pad_x, max(line_widths) + 2 * pad_x)
        panel_height = text_height + 2 * pad_y
        # Reserve the bottom 8.5% as a dedicated subtitle safe area, below the figures.
        panel_bottom = int(height * 0.985)
        panel_top = panel_bottom - panel_height
        min_top = int(height * 0.905)
        if panel_top < min_top:
            raise ValueError(
                f"Hindi caption exceeds the safe-area height: {panel_height}px > "
                f"{panel_bottom - min_top}px"
            )
        panel_left = (width - panel_width) // 2
        panel_right = panel_left + panel_width
        draw.rounded_rectangle(
            (panel_left, panel_top, panel_right, panel_bottom),
            radius=max(12, int(font_size * 0.24)),
            fill=(13, 21, 34),
            outline=(255, 205, 74),
            width=max(2, int(min(width, height) * 0.002)),
        )
        y = panel_top + pad_y
        for line, box, line_height in zip(lines, line_boxes, line_heights):
            # Correct for font bearings so matras and descenders remain inside the panel.
            x = (width - (box[2] - box[0])) // 2 - box[0]
            draw.text((x, y - box[1]), line, font=font, fill=(255, 255, 255),
                      stroke_width=stroke, stroke_fill=(0, 0, 0))
            y += line_height + gap
    return np.asarray(frame)


async def render_video(project, job_id, mode, voice_generator, work_dir, output_dir,
                       enforce_duration=False, artwork_provider=None, require_ai_artwork=False):
    """Render distinct illustrated shots; production runs reject procedural fallback art."""
    if mode not in ("short", "long"):
        raise ValueError("mode must be short or long")
    scenes = project.get("scenes") if isinstance(project, dict) else None
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("project must contain a non-empty scenes list")
    parable_profile = project.get("profile") == "parable_reel_v1"
    if parable_profile:
        if mode != "short":
            raise ValueError("parable_reel_v1 is a vertical Short profile")
        if not 6 <= len(scenes) <= 8:
            raise ValueError("parable_reel_v1 requires 6-8 scenes")
        voice_ids = []
        expected_start = 0.0
        for index, scene in enumerate(scenes):
            if not isinstance(scene, dict):
                raise ValueError(f"scene {index} must be an object")
            voice_id = str(scene.get("voice_id", "")).strip()
            if not voice_id:
                raise ValueError(f"scene {index} is missing a unique voice_id")
            voice_ids.append(voice_id)
            if scene.get("transition") != "hard_cut":
                raise ValueError(f"scene {index} must use hard_cut")
            start, end = float(scene.get("start_s", -1)), float(scene.get("end_s", -1))
            if abs(start - expected_start) > 0.01 or end <= start:
                raise ValueError(f"scene {index} timing must be contiguous and positive")
            expected_start = end
            beats = scene.get("captions_2_to_4_words")
            if not isinstance(beats, list) or not beats:
                raise ValueError(f"scene {index} needs semantic caption beats")
            if any(not 2 <= len(str(beat).split()) <= 4 for beat in beats):
                raise ValueError(f"scene {index} captions must be 2-4 words")
        if len(set(voice_ids)) != len(voice_ids):
            raise ValueError("parable scene voice_id values must be unique")
        if not 28.0 <= expected_start <= 32.0:
            raise ValueError("parable reel scene timing must total 28-32 seconds")
        characters = project.get("characters")
        if not isinstance(characters, list) or not 1 <= len(characters) <= 2:
            raise ValueError("parable reel requires one or two globally locked characters")
        for character in characters:
            anchor = character.get("anchor", {})
            if not all(0.0 <= float(anchor.get(k, -1)) <= 1.0 for k in ("x", "y")):
                raise ValueError("each parable character needs normalized locked x/y anchors")
            if character.get("design_lock", {}).get("limb_topology") != "fixed_no_morph":
                raise ValueError("character limb topology must be fixed_no_morph")
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict) or not str(scene.get("narration", "")).strip():
            raise ValueError(f"scene {index} must be an object with non-empty narration")
        if artwork_provider and not str(scene.get("visual_prompt", "")).strip():
            raise ValueError(f"scene {index} is missing its visual_prompt")
    width, height = (1080, 1920) if mode == "short" else (1920, 1080)
    job_dir = Path(work_dir) / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    clips, audios, sources, signatures = [], [], [], []
    scene_images = []
    sfx_events = []
    audio_catalog = build_audio_catalog(AUDIO_ROOT) if SFX_ROOT.exists() else {"assets": []}
    elapsed_seconds = 0.0
    try:
        for i, scene in enumerate(scenes):
            if artwork_provider is not None:
                artwork, source = artwork_provider(scene, i, width, height)
                if not isinstance(artwork, Image.Image):
                    raise RuntimeError(f"Scene {i} artwork provider did not return a PIL image")
                artwork = ImageOps.fit(artwork.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)
                if require_ai_artwork and source not in {"image_endpoint", "cloudflare_workers_ai"}:
                    raise RuntimeError(
                        f"Production visual gate blocked scene {i}: AI scene artwork unavailable or unapproved ({source}). "
                        "Fix the image-generation endpoint; procedural fallback is not approval-ready."
                    )
            else:
                if require_ai_artwork:
                    raise RuntimeError(
                        "Production visual gate blocked rendering: no scene artwork provider is connected."
                    )
                artwork = Image.fromarray(
                    _draw_scene(scene, i, 0.2, 1.0, width, height, include_characters=False)
                ).convert("RGB")
                source = "procedural_2d_stickman"

            # Duplicate-image rejection is a production AI-artwork check.
            # Procedural fallback is already blocked from production and may repeat
            # deterministic compositions in unit tests; do not mask duration tests.
            if source == "image_endpoint":
                signature = _artwork_signature(artwork)
                for previous_index, previous in signatures:
                    mean_difference = float(
                        np.abs(signature.astype(np.int32) - previous.astype(np.int32)).mean()
                    )
                    if mean_difference < 1.5:
                        raise RuntimeError(
                            f"Visual QA blocked duplicate artwork: scenes {previous_index} and {i} "
                            f"are near-identical (mean pixel difference {mean_difference:.2f})."
                        )
                signatures.append((i, signature))
            scene_images.append(artwork)
            sources.append(str(source))
            camera_artwork = _prepare_camera_artwork(artwork, width, height)

            voice_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(scene.get("voice_id", f"scene_{i:02d}")))
            audio_path = job_dir / f"{voice_slug}.mp3"
            await voice_generator(scene["narration"], audio_path)
            audio = AudioFileClip(str(audio_path))
            audios.append(audio)
            duration = max(0.8, audio.duration)
            scene_events = plan_scene_effect(scene, audio_catalog, max_effects=2)
            covered = {event["category"] for event in scene_events}
            # A missing CC0 asset must not silently remove sound design. Fill up
            # to two scene-relevant cues with locally synthesized original effects.
            for category in scene_effect_categories(scene):
                if len(scene_events) >= 2:
                    break
                if category in covered:
                    continue
                cue_path = job_dir / f"scene_{i:02d}_{category}_sfx.wav"
                generate_original_sfx(category, cue_path)
                scene_events.append({
                    "category": category,
                    "path": str(cue_path),
                    "offset_seconds": 0.14 + 0.48 * len(scene_events),
                    "gain": 0.12,
                    "selection_basis": "original_local_synthesis",
                })
                covered.add(category)
            for event in scene_events:
                event["offset_seconds"] += elapsed_seconds
                sfx_events.append(event)
            elapsed_seconds += max(0.0, duration - 0.22)

            def frame(t, image=camera_artwork, text=scene["narration"], dur=duration, idx=i, shot=scene):
                # Both procedural and AI environments are static per shot. The cast is
                # rendered independently on a transparent layer every frame, allowing
                # real limb motion without re-rasterizing the full 1080p background.
                return _captioned_artwork_frame(
                    image, text, t, dur, width, height, idx, shot
                )

            clip = VideoClip(frame, duration=duration).set_audio(audio).set_fps(FPS)
            if not parable_profile:
                clip = clip.crossfadein(0.22)
            clips.append(clip)

        overlap = 0.0 if parable_profile else 0.22
        timeline_duration = composed_duration_seconds([clip.duration for clip in clips], overlap)
        if enforce_duration:
            minimum, maximum = ((28.0, 32.0) if parable_profile else
                                ((35.0, 70.0) if mode == "short" else (300.0, 600.0)))
            if not minimum <= timeline_duration <= maximum:
                raise ValueError(
                    f"{mode} narration timeline is {timeline_duration:.2f}s; "
                    f"expected {minimum:.0f}-{maximum:.0f}s. Adjust the script/TTS before encoding."
                )
        final = concatenate_videoclips(
            clips, method="compose", padding=0.0 if parable_profile else -0.22
        )
        out = Path(output_dir) / f"{job_id}_{mode}.mp4"
        final.write_videofile(
            str(out), fps=FPS, codec="libx264", audio_codec="aac",
            audio_bitrate="192k", bitrate="4500k" if mode == "short" else "6500k",
            ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            threads=2, preset="medium", logger=None,
        )
        # Layer verified local music and scene-timed effects after the narration render.
        license_file = AUDIO_ROOT / "LICENSES.json"
        license_data = json.loads(license_file.read_text("utf-8")) if license_file.exists() else {}
        music_candidates = sorted(MUSIC_ROOT.glob("*")) if MUSIC_ROOT.exists() else []
        music_path = next((
            p for p in music_candidates
            if p.suffix.lower() in {".mp3", ".ogg", ".wav", ".m4a", ".flac"}
            and license_data.get(p.relative_to(AUDIO_ROOT).as_posix(), {}).get("license") not in {None, "", "UNVERIFIED"}
            and license_data.get(p.relative_to(AUDIO_ROOT).as_posix(), {}).get("commercial_use", False)
        ), None)
        # Kenney Music Jingles are short transition cues, not long-form beds.
        # Use an original locally synthesized ambient bed unless a cleared bed exists.
        if music_path is None:
            music_path = generate_original_music_bed(job_dir / "original_finance_ambient.wav")
        mixed = out.with_name(out.stem + "_mixed.mp4")
        mix_video_audio(out, mixed, music_path=music_path, sfx_events=sfx_events)
        mixed.replace(out)
        audio_report = audio_quality_check(out)
        (job_dir / "audio_qc.json").write_text(
            json.dumps(audio_report, ensure_ascii=False, indent=2), "utf-8"
        )
        log.info("Audio QC passed: %s", audio_report)

        thumb = scene_images[0].copy()
        if artwork_provider is None:
            from illustrated_scene import render_character_overlay
            overlay = render_character_overlay(scenes[0], 0, 0.5, 1.0, width, height)
            thumb = Image.alpha_composite(thumb.convert("RGBA"), overlay).convert("RGB")
        thumb = ImageOps.fit(thumb, (1280, 720), method=Image.Resampling.LANCZOS)
        thumb_draw = ImageDraw.Draw(thumb)
        title = str(project.get("title", "Hindi Finance Story"))[:55]
        title_font = _font(46, True, title)
        thumb_draw.rounded_rectangle((28, 520, 1252, 692), radius=24, fill=(8, 12, 20))
        thumb_draw.text((640, 606), title, font=title_font, fill=WHITE, anchor="mm",
                        stroke_width=2, stroke_fill=INK)
        thumb_path = Path(output_dir) / f"{job_id}_thumbnail.jpg"
        thumb.save(thumb_path, quality=94)
        final.close()
        return out, sorted(set(sources))
    finally:
        for clip in clips:
            try:
                clip.close()
            except Exception:
                pass
        for audio in audios:
            try:
                audio.close()
            except Exception:
                pass
