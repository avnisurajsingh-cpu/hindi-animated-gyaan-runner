"""Evidence-driven, persistent quality-improvement memory for production runs.

The engine never labels a change successful merely because it was suggested.
Only measured before/after evidence can mark an improvement as verified.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ISSUE_DIRECTIVES = {
    "visual_quality": {
        "agents": ["scene_visuals", "quality_control"],
        "instruction": (
            "Prioritize scene-specific composition, coherent environments, "
            "clear subject hierarchy, consistent lighting/materials, and "
            "reference-aligned visual storytelling. Do not reuse generic "
            "backgrounds when the scene requires a distinct setting."
        ),
    },
    "3d_quality": {
        "agents": ["scene_visuals", "video_editor", "quality_control"],
        "instruction": (
            "Review the previous 3D scene defects before building new scenes. "
            "Improve environment geometry, material response, lighting, camera "
            "composition, scale, and visual continuity; preserve the approved "
            "reference style and do not substitute flat placeholder scenery."
        ),
    },
    "audio_quality": {
        "agents": ["voice_sound", "video_editor", "quality_control"],
        "instruction": (
            "Check Hindi narration intelligibility, clipping, silence, music/SFX "
            "balance, and synchronization. Keep narration dominant and avoid "
            "music masking speech."
        ),
    },
    "pacing": {
        "agents": ["hindi_scriptwriter", "video_editor", "quality_control"],
        "instruction": (
            "Improve scene pacing and transitions. Each scene must advance one "
            "clear idea; avoid static holds and repetitive visual beats."
        ),
    },
    "render_performance": {
        "agents": ["video_editor"],
        "instruction": (
            "Profile render time and memory before changing settings. Reuse only "
            "deterministic, unchanged assets; preserve output quality and record "
            "actual CPU/GPU/cache telemetry. Never claim GPU acceleration without "
            "device-level evidence."
        ),
    },
}

AGENT_FAILURE_DIRECTIVES = {
    "hindi_scriptwriter": "Rework the script stage around clear, accurate Hindi explanations, a stronger opening, non-repetitive scenes, and a concrete worked example.",
    "seo_metadata": "Validate metadata accuracy and relevance; avoid unsupported claims, misleading hooks, and keyword stuffing.",
    "topic_strategy": "Use previous topic-selection failures to choose a distinct, useful topic; do not repeat recent topics or copy competitor titles.",
    "scene_visuals": "Investigate the recorded artwork-provider failure and validate each generated image before render.",
    "voice_sound": "Investigate the recorded TTS/audio failure; validate the produced audio file and duration before muxing.",
    "video_editor": "Inspect the previous render failure and profile the failing stage; do not retry a non-idempotent render blindly.",
    "quality_control": "Resolve the exact failed QC contract before approval; do not weaken thresholds to obtain a pass.",
    "thumbnail": "Validate thumbnail extraction, dimensions, readability, and file integrity before handoff.",
}


class ContinuousImprovementEngine:
    """Loads prior evidence, prepares next-run directives, and stores outcomes."""

    VERSION = 1
    MAX_RECORDS = 200

    def __init__(self, history_path: str | Path | None = None) -> None:
        configured = history_path or os.getenv("QUALITY_IMPROVEMENT_HISTORY")
        self.history_path = Path(configured) if configured else (
            Path(__file__).resolve().parent / "data" / "quality_improvement_history.json"
        )

    def _load(self) -> list[dict[str, Any]]:
        if not self.history_path.exists():
            return []
        try:
            payload = json.loads(self.history_path.read_text(encoding="utf-8"))
            records = payload.get("records", []) if isinstance(payload, dict) else []
            return [item for item in records[-self.MAX_RECORDS:] if isinstance(item, dict)] if isinstance(records, list) else []
        except (OSError, ValueError, TypeError):
            # Preserve the damaged file for diagnosis; do not overwrite silently.
            return []

    def prepare(self, context: Any) -> list[dict[str, Any]]:
        records = self._load()
        if not records:
            context.data["improvement_memory"] = {"status": "cold_start", "records": 0}
            context.data["improvement_directives"] = []
            context.record("quality_improvement_director", "completed",
                           memory_status="cold_start", directives=0)
            return []

        previous = records[-1]
        directives: list[dict[str, Any]] = []
        seen: set[str] = set()

        # Keep unresolved feedback across intervening runs; a failed run must not
        # erase the user's last visual/audio review. De-duplicate by issue/agent.
        for source_record in reversed(records[-5:]):
            feedback = source_record.get("quality_feedback", {})
            issues = feedback.get("issues", []) if isinstance(feedback, dict) else []
            if not isinstance(issues, list):
                issues = []
            for issue in issues:
                key = str(issue).strip().lower().replace("-", "_").replace(" ", "_")
                spec = ISSUE_DIRECTIVES.get(key)
                if spec and key not in seen:
                    directives.append({
                        "issue": key,
                        "agents": list(spec["agents"]),
                        "instruction": spec["instruction"],
                        "evidence": "explicit_human_review",
                        "source_job_id": source_record.get("job_id"),
                    })
                    seen.add(key)

            for stage in source_record.get("agent_stages", []):
                if not isinstance(stage, dict) or stage.get("status") != "failed":
                    continue
                agent = str(stage.get("agent", ""))
                instruction = AGENT_FAILURE_DIRECTIVES.get(agent)
                key = "failure:" + agent
                if instruction and key not in seen:
                    directives.append({
                        "issue": key,
                        "agents": [agent],
                        "instruction": instruction,
                        "evidence": "recorded_stage_failure",
                        "source_job_id": source_record.get("job_id"),
                    })
                    seen.add(key)

            artwork_sources = source_record.get("artwork_sources", [])
            if isinstance(artwork_sources, list) and any(
                "fallback" in str(source).lower() for source in artwork_sources
            ):
                key = "fallback_artwork_detected"
                if key not in seen:
                    directives.append({
                        "issue": key,
                        "agents": ["scene_visuals", "quality_control"],
                        "instruction": (
                            "The prior render used fallback artwork. Attempt the configured "
                            "primary scene-art provider first, record the actual provider "
                            "for every scene, and flag fallback frames for visual review. "
                            "Do not describe fallback artwork as AI-generated."
                        ),
                        "evidence": "recorded_artwork_source",
                        "source_job_id": source_record.get("job_id"),
                    })
                    seen.add(key)

        context.data["improvement_memory"] = {
            "status": "loaded",
            "records": len(records),
            "previous_job_id": previous.get("job_id"),
            "previous_status": previous.get("status"),
        }
        context.data["improvement_directives"] = directives
        context.record("quality_improvement_director", "completed",
                       memory_status="loaded", directives=len(directives),
                       source_job_id=previous.get("job_id"))
        return directives

    def record_outcome(self, job: dict[str, Any], context: Any) -> dict[str, Any]:
        records = self._load()
        qc = context.data.get("qc", {})
        media = qc.get("media", {}) if isinstance(qc, dict) else {}
        feedback = job.get("quality_feedback", context.data.get("quality_feedback", {}))
        if not isinstance(feedback, dict):
            feedback = {}
        feedback_issues = feedback.get("issues", [])
        if not isinstance(feedback_issues, list):
            feedback_issues = []
        record = {
            "job_id": job.get("job_id", context.job_id),
            "mode": job.get("mode", context.mode),
            "status": job.get("status", "unknown"),
            "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            "topic": job.get("topic", ""),
            "media_metrics": {
                key: media[key] for key in (
                    "duration_seconds", "width", "height", "fps",
                    "pixel_format", "audio_codec", "size_bytes"
                ) if key in media
            },
            "artwork_sources": job.get("artwork_sources", []),
            "agent_stages": list(context.stages),
            "quality_feedback": {
                "issues": [
                    str(issue).strip().lower().replace("-", "_").replace(" ", "_")
                    for issue in feedback_issues
                    if str(issue).strip()
                ],
                "notes": str(feedback.get("notes", ""))[:2000],
            },
            "directives_applied": [
                item.get("issue") for item in context.data.get("improvement_directives", [])
                if isinstance(item, dict)
            ],
            "verification": {
                "status": "not_measured",
                "reason": "No like-for-like before/after quality evidence was supplied.",
            },
        }
        records.append(record)
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"version": self.VERSION, "records": records[-self.MAX_RECORDS:]},
                             ensure_ascii=False, indent=2)
        fd, temp_name = tempfile.mkstemp(
            prefix=self.history_path.name + ".", suffix=".tmp",
            dir=str(self.history_path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, self.history_path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        return record
