import tempfile
import unittest
from pathlib import Path

from agents import JobContext, SceneVisualAgent, VoiceSoundAgent, Orchestrator
from continuous_improvement import ContinuousImprovementEngine


class ContinuousImprovementTests(unittest.TestCase):
    def test_cold_start_is_explicit_and_does_not_invent_feedback(self):
        with tempfile.TemporaryDirectory() as directory:
            context = JobContext("cold-start", "short")
            engine = ContinuousImprovementEngine(Path(directory) / "history.json")
            directives = engine.prepare(context)
            self.assertEqual(directives, [])
            self.assertEqual(context.data["improvement_memory"]["status"], "cold_start")
            self.assertEqual(context.stages[-1]["agent"], "quality_improvement_director")

    def test_review_feedback_and_failed_agents_become_next_run_directives(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            engine = ContinuousImprovementEngine(path)
            previous = JobContext("previous-job", "long")
            previous.data["qc"] = {"media": {"width": 1920, "height": 1080, "fps": "30/1"}}
            previous.record("scene_visuals", "failed", error="RuntimeError")
            job = {
                "job_id": "previous-job",
                "mode": "long",
                "status": "rejected",
                "topic": "3D scene quality",
                "quality_feedback": {"issues": ["3d_quality", "audio_quality"], "notes": "Scene feels flat."},
                "artwork_sources": ["cloudflare_workers_ai"],
            }
            engine.record_outcome(job, previous)

            current = JobContext("current-job", "long")
            directives = engine.prepare(current)
            issues = {item["issue"] for item in directives}
            self.assertIn("3d_quality", issues)
            self.assertIn("audio_quality", issues)
            self.assertIn("failure:scene_visuals", issues)
            self.assertEqual(current.data["improvement_memory"]["previous_job_id"], "previous-job")
            self.assertTrue(all(item["source_job_id"] == "previous-job" for item in directives))

    def test_unresolved_feedback_survives_an_intervening_failed_run(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ContinuousImprovementEngine(Path(directory) / "history.json")
            reviewed = JobContext("reviewed-job", "short")
            engine.record_outcome({
                "job_id": "reviewed-job", "status": "rejected",
                "quality_feedback": {"issues": ["visual_quality"]},
            }, reviewed)
            failed = JobContext("failed-job", "short")
            failed.record("video_editor", "failed", error="RuntimeError")
            engine.record_outcome({
                "job_id": "failed-job", "status": "failed",
            }, failed)
            current = JobContext("next-job", "short")
            directives = engine.prepare(current)
            self.assertIn("visual_quality", {item["issue"] for item in directives})
            self.assertEqual(
                next(item for item in directives if item["issue"] == "visual_quality")["source_job_id"],
                "reviewed-job",
            )

    def test_fallback_art_is_flagged_for_next_scene_agent(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ContinuousImprovementEngine(Path(directory) / "history.json")
            previous = JobContext("fallback-job", "short")
            engine.record_outcome({
                "job_id": "fallback-job", "status": "approved",
                "artwork_sources": ["fallback_vector"],
            }, previous)
            current = JobContext("next-job", "short")
            directives = engine.prepare(current)
            directive = next(item for item in directives if item["issue"] == "fallback_artwork_detected")
            self.assertIn("scene_visuals", directive["agents"])
            self.assertIn("Do not describe fallback artwork as AI-generated", directive["instruction"])

    def test_scene_agent_applies_directives_to_prompt_without_mutating_original(self):
        context = JobContext("scene-directive", "short")
        context.data["improvement_directives"] = [{
            "issue": "visual_quality",
            "agents": ["scene_visuals"],
            "instruction": "Improve lighting and environment depth.",
        }]
        original = {"visual_prompt": "A person saving money"}
        captured = {}
        class FakeImage:
            size = (1080, 1920)
        def provider(scene, index, width, height):
            captured["scene"] = scene
            return FakeImage(), "test_provider"
        bound = SceneVisualAgent().bind_artwork_provider(context, provider)
        bound(original, 0, 1080, 1920)
        self.assertIn("Improve lighting and environment depth", captured["scene"]["visual_prompt"])
        self.assertEqual(original["visual_prompt"], "A person saving money")

    def test_voice_agent_receives_audio_quality_directives(self):
        import asyncio
        context = JobContext("voice-quality", "short")
        context.data["improvement_directives"] = [{
            "issue": "audio_quality",
            "agents": ["voice_sound"],
            "instruction": "Improve narration clarity.",
        }]
        received = {}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "voice.mp3"
            async def generator(text, path, quality_directives=None):
                received["directives"] = quality_directives
                Path(path).write_bytes(b"test-audio" * 200)
            result = asyncio.run(VoiceSoundAgent().bind_voice_generator(
                context, generator
            )("नमस्ते", str(output)))
        self.assertIsNone(result)
        self.assertEqual(received["directives"], ["Improve narration clarity."])

    def test_scriptwriter_receives_previous_pacing_feedback(self):
        import asyncio
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "history.json"
            engine = ContinuousImprovementEngine(history_path)
            previous = JobContext("reviewed-job", "short")
            engine.record_outcome({
                "job_id": "reviewed-job", "status": "rejected",
                "quality_feedback": {"issues": ["pacing"], "notes": "Scenes repeat."},
            }, previous)
            captured = {}
            async def render(script):
                return ("test.mp4", ["test_artwork"])
            def script_fn(topic):
                captured["topic"] = topic
                return {
                    "title": "Test", "description": "Description", "tags": [],
                    "scenes": [
                        {"narration": f"दृश्य नंबर {index + 1}।",
                         "visual_prompt": f"Detailed finance scene illustration number {index + 1}."}
                        for index in range(14)
                    ],
                }
            result = asyncio.run(Orchestrator(improvement_history_path=str(history_path)).execute(
                context=JobContext("script-quality", "short"),
                research_fn=lambda: {"source": "test", "videos": [], "limitations": []},
                topic_fn=lambda research: {"topic": "Test topic"},
                script_fn=script_fn,
                render_fn=render,
                qc_fn=lambda rendered: {"passed": True},
            ))
            self.assertIn("Improve scene pacing", captured["topic"]["_quality_improvement_directives"][0])
            self.assertTrue(result["qc"]["passed"])

    def test_suggestions_are_never_marked_verified_without_comparable_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = ContinuousImprovementEngine(Path(directory) / "history.json")
            context = JobContext("unverified-job", "short")
            record = engine.record_outcome({"job_id": "unverified-job", "status": "approved"}, context)
            self.assertEqual(record["verification"]["status"], "not_measured")
            self.assertIn("before/after", record["verification"]["reason"])


if __name__ == "__main__":
    unittest.main()
