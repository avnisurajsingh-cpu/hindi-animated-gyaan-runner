"""Render one AI-illustrated Hindi Short for visual acceptance; never uploads or contacts Telegram."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bot


async def main() -> None:
    if not bot.has_image_generation_config():
        raise RuntimeError(
            "Cloudflare Workers AI credentials or IMAGE_GEN_URL are required for the reference-style pilot. "
            "Production fallback artwork is intentionally blocked."
        )

    topic = bot.choose_topic()
    project = bot.generate_script(topic, "short")
    if len(project.get("scenes", [])) != 14:
        raise RuntimeError("Pilot script must contain exactly 14 scenes.")

    prompt_keys = {
        " ".join(scene.get("visual_prompt", "").lower().split())
        for scene in project["scenes"]
    }
    if len(prompt_keys) != 14:
        raise RuntimeError("Pilot script contains repeated visual prompts.")

    job_id = "reference-pilot-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    video_path, artwork_sources = await bot.render_video(
        project=project,
        job_id=job_id,
        mode="short",
        enforce_duration=True,
    )
    if not artwork_sources or any(source not in {"cloudflare_workers_ai", "image_endpoint"} for source in artwork_sources):
        raise RuntimeError(
            f"Pilot did not use configured AI-generated artwork for every scene: {artwork_sources}"
        )

    media = bot.ffprobe_check(video_path)
    bot.validate_video_duration(media, "short")
    bot.validate_video_profile(media, "short")

    script_path = bot.OUTPUT_DIR / f"{job_id}_script.json"
    script_path.write_text(
        json.dumps(project, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    contact_sheet = bot.OUTPUT_DIR / f"{job_id}_contact-sheet.jpg"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(video_path),
            "-vf", "fps=1/4,scale=360:-1,tile=3x4",
            "-frames:v", "1", str(contact_sheet),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    if not contact_sheet.is_file() or contact_sheet.stat().st_size < 10_000:
        raise RuntimeError("Pilot contact sheet was not generated.")

    qa = {
        "job_id": job_id,
        "topic": topic,
        "title": project["title"],
        "scene_count": len(project["scenes"]),
        "artwork_sources": artwork_sources,
        "media": media,
        "visual_gate": "passed: every scene used Cloudflare Workers AI or configured image endpoint; fallback rejected",
        "upload": "not attempted",
        "telegram": "not contacted; this is an artifact-only visual pilot",
    }
    qa_path = bot.OUTPUT_DIR / f"{job_id}_qa.json"
    qa_path.write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")

    print("REFERENCE_PILOT_VIDEO=" + str(video_path))
    print("REFERENCE_PILOT_CONTACT_SHEET=" + str(contact_sheet))
    print("REFERENCE_PILOT_QA=" + str(qa_path))
    print("REFERENCE_PILOT_MEDIA=" + json.dumps(media))
    print("REFERENCE_PILOT_SCENES=14")
    print("REFERENCE_PILOT_ARTWORK=image_endpoint")
    print("YOUTUBE_UPLOAD=NOT_ATTEMPTED")


if __name__ == "__main__":
    asyncio.run(main())
