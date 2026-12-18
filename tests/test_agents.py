import asyncio
import unittest
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from agents import (JobContext, Orchestrator, CompetitorResearchAgent, TopicStrategyAgent,
                    SEOAgent, SceneVisualAgent, VoiceSoundAgent, ScriptwritingAgent,
                    VideoEditorAgent, ThumbnailAgent, QualityControlAgent, TelegramApprovalAgent, Agent)
from agent_supervisor import AgentHealthRepairAgent
import bot
import analytics_report


class AgentTests(unittest.TestCase):
    def test_competitor_agent_reports_empty_feed_honestly(self):
        with patch("urllib.request.urlopen", side_effect=OSError("offline")), \
             patch.dict(os.environ, {"YOUTUBE_DATA_API_KEY": "", "COMPETITOR_CHANNEL_IDS": ""}):
            result = CompetitorResearchAgent().research()
        self.assertEqual(result["source"], "rss_titles_dates_only")
        self.assertEqual(result["configured_channels"], 4)
        self.assertEqual(result["videos"], [])
        self.assertEqual(len(result["failures"]), 4)
        self.assertTrue(result["limitations"])

    def test_competitor_research_works_without_youtube_api_key(self):
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return b'''<?xml version="1.0" encoding="UTF-8"?>
                <feed xmlns="http://www.w3.org/2005/Atom"
                      xmlns:yt="http://www.youtube.com/xml/schemas/2015">
                  <entry>
                    <title>Hindi personal finance basics</title>
                    <published>2026-12-14T10:00:00+00:00</published>
                    <yt:videoId>rssVideo123</yt:videoId>
                  </entry>
                </feed>'''

        with patch.dict(os.environ, {
            "YOUTUBE_DATA_API_KEY": "",
            "COMPETITOR_CHANNEL_IDS": "UCtestChannel",
        }):
            with patch("urllib.request.urlopen", return_value=FakeResponse()):
                result = CompetitorResearchAgent().research()
        self.assertEqual(result["source"], "rss_titles_dates_only")
        self.assertEqual(result["videos"][0]["video_id"], "rssVideo123")
        self.assertEqual(result["videos"][0]["format"], "unknown")
        self.assertNotIn("views", result["videos"][0])
        self.assertTrue(any("without" in item.lower() or "not configured" in item.lower()
                            for item in result["limitations"]))

    def test_competitor_research_classifies_public_video_format(self):
        import json
        import urllib.parse

        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return self.payload

        rss = b'''<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:yt="http://www.youtube.com/xml/schemas/2015">
          <entry>
            <title>UPI safety tips in Hindi</title>
            <published>2026-12-14T10:00:00+00:00</published>
            <yt:videoId>video123</yt:videoId>
          </entry>
        </feed>'''
        api = json.dumps({
            "items": [{
                "id": "video123",
                "statistics": {"viewCount": "1200", "likeCount": "50", "commentCount": "8"},
                "contentDetails": {"duration": "PT1M2S"},
            }]
        }).encode()
        with patch.dict(os.environ, {
            "YOUTUBE_DATA_API_KEY": "test-key",
            "COMPETITOR_CHANNEL_IDS": "UCtestChannel",
        }):
            with patch("urllib.request.urlopen", side_effect=[FakeResponse(rss), FakeResponse(api)]):
                result = CompetitorResearchAgent().research()
        self.assertEqual(result["source"], "youtube_data_api_public_statistics")
        self.assertEqual(len(result["videos"]), 1)
        self.assertEqual(result["videos"][0]["format"], "short")
        self.assertEqual(result["videos"][0]["duration_seconds"], 62)
        self.assertEqual(result["videos"][0]["views"], 1200)

    def test_scene_art_fallback_creates_valid_scene_specific_images(self):
        phone = bot.make_fallback_art(
            {"badge": "SCAM ALERT", "visual_prompt": "mobile phone online scam"},
            0, 360, 640,
        )
        growth = bot.make_fallback_art(
            {"badge": "COMPOUNDING", "visual_prompt": "compound growth chart"},
            1, 360, 640,
        )
        self.assertEqual(phone.size, (360, 640))
        self.assertEqual(growth.size, (360, 640))
        self.assertNotEqual(list(phone.getdata()), list(growth.getdata()))

    def test_full_short_render_produces_playable_mp4_and_thumbnail(self):
        import asyncio
        import shutil
        import subprocess
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_audio = root / "source.mp3"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i",
                 "sine=frequency=440:duration=0.7", "-codec:a", "libmp3lame",
                 str(source_audio)],
                check=True, capture_output=True,
            )
            output_dir = root / "output"
            work_dir = root / "work"
            output_dir.mkdir()
            work_dir.mkdir()

            async def fake_voice(text, path):
                shutil.copyfile(source_audio, path)

            def fake_art(scene, index, width, height):
                color = (25 + index * 30, 50, 90)
                return Image.new("RGB", (width, height), color), "test_scene_art"

            project = {
                "title": "पैसे बचाने की आसान सीख",
                "scenes": [
                    {"narration": "पहला छोटा दृश्य।", "visual_prompt": "saving", "badge": "बचत"},
                    {"narration": "दूसरा छोटा दृश्य।", "visual_prompt": "budget", "badge": "बजट"},
                ],
            }
            with patch.object(bot, "OUTPUT_DIR", output_dir), \
                 patch.object(bot, "WORK_DIR", work_dir), \
                 patch.object(bot, "generate_voice", side_effect=fake_voice), \
                 patch.object(bot, "fetch_scene_artwork", side_effect=fake_art), \
                 patch.dict(os.environ, {"ENABLE_STICKMAN_ANIMATION": "true"}):
                video_path, sources = asyncio.run(
                    bot.render_video(project, "ci-short-render", "short")
                )
                qc = bot.ffprobe_check(video_path)

            self.assertTrue(video_path.is_file())
            self.assertTrue((output_dir / "ci-short-render_thumbnail.jpg").is_file())
            self.assertEqual(sources, ["test_scene_art"])
            self.assertEqual((qc["width"], qc["height"]), (1080, 1920))
            self.assertEqual(qc["audio_codec"], "aac")
            self.assertGreaterEqual(qc["duration_seconds"], 1.0)

    def test_full_long_render_produces_playable_mp4_and_thumbnail(self):
        import asyncio
        import shutil
        import subprocess
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_audio = root / "source.mp3"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i",
                 "sine=frequency=330:duration=0.7", "-codec:a", "libmp3lame",
                 str(source_audio)],
                check=True, capture_output=True,
            )
            output_dir = root / "output"
            work_dir = root / "work"
            output_dir.mkdir()
            work_dir.mkdir()

            async def fake_voice(text, path):
                shutil.copyfile(source_audio, path)

            def fake_art(scene, index, width, height):
                return Image.new("RGB", (width, height), (35, 65 + index * 20, 100)), "test_scene_art"

            project = {
                "title": "लंबी वीडियो रेंडर टेस्ट",
                "scenes": [
                    {"narration": "पहला दृश्य।", "visual_prompt": "saving", "badge": "बचत"},
                    {"narration": "दूसरा दृश्य।", "visual_prompt": "budget", "badge": "बजट"},
                ],
            }
            with patch.object(bot, "OUTPUT_DIR", output_dir), \
                 patch.object(bot, "WORK_DIR", work_dir), \
                 patch.object(bot, "generate_voice", side_effect=fake_voice), \
                 patch.object(bot, "fetch_scene_artwork", side_effect=fake_art), \
                 patch.dict(os.environ, {"ENABLE_STICKMAN_ANIMATION": "true"}):
                video_path, sources = asyncio.run(
                    bot.render_video(project, "ci-long-render", "long")
                )
                qc = bot.ffprobe_check(video_path)

            self.assertTrue(video_path.is_file())
            self.assertTrue((output_dir / "ci-long-render_thumbnail.jpg").is_file())
            self.assertEqual(sources, ["test_scene_art"])
            self.assertEqual((qc["width"], qc["height"]), (1920, 1080))
            self.assertEqual(qc["audio_codec"], "aac")
            self.assertGreaterEqual(qc["duration_seconds"], 1.0)

    def test_offline_espeak_hindi_fallback_when_network_tts_fails(self):
        import asyncio
        import sys
        import types
        import subprocess

        class BrokenEdge:
            def __init__(self, *args, **kwargs):
                pass
            async def save(self, path):
                raise RuntimeError("simulated Edge TTS outage")

        class BrokenGoogleTTS:
            def __init__(self, **kwargs):
                pass
            def save(self, path):
                raise RuntimeError("simulated Google TTS outage")

        fake_gtts = types.ModuleType("gtts")
        fake_gtts.gTTS = BrokenGoogleTTS
        original = bot.edge_tts.Communicate
        bot.edge_tts.Communicate = BrokenEdge
        sys.modules["gtts"] = fake_gtts
        async def no_wait(seconds):
            return None
        try:
            with tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "offline-hindi.mp3"
                with patch.object(bot.asyncio, "sleep", side_effect=no_wait):
                    asyncio.run(bot.generate_voice("नमस्ते, यह हिंदी आवाज़ परीक्षण है।", output))
                self.assertTrue(output.exists())
                self.assertGreater(output.stat().st_size, 1024)
                subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                     "-of", "default=noprint_wrappers=1", str(output)],
                    check=True, capture_output=True,
                )
        finally:
            bot.edge_tts.Communicate = original
            sys.modules.pop("gtts", None)

    def test_telegram_video_retries_pre_upload_connect_timeout(self):
        import requests

        class FakeResponse:
            def raise_for_status(self):
                return None
            def json(self):
                return {"ok": True, "result": {"message_id": 123}}

        with tempfile.TemporaryDirectory() as directory:
            preview = Path(directory) / "preview.mp4"
            preview.write_bytes(b"fake-mp4-preview")
            with patch.object(bot, "TELEGRAM_BOT_TOKEN", "test-token"), \
                 patch.object(bot, "TELEGRAM_CHAT_ID", "12345"), \
                 patch.object(bot, "VIDEO_MODE", "short"), \
                 patch("requests.post", side_effect=[requests.exceptions.ConnectTimeout("connect timeout"), FakeResponse()]) as post, \
                 patch.object(bot.time, "sleep"):
                message_id = bot.send_telegram_video(
                    preview, {"title": "Test finance video"}, "job123",
                    {"duration_seconds": 50, "width": 720, "height": 1280, "fps": "30/1"},
                    ["fallback_vector"],
                )
        self.assertEqual(message_id, 123)
        self.assertEqual(post.call_count, 2)

    def test_finance_script_generation_enforces_short_and_long_scene_counts(self):
        for mode, count in (("short", 14), ("long", 48)):
            payload = {
                "title": "हिंदी फाइनेंस वीडियो",
                "description": "सामान्य वित्तीय शिक्षा, व्यक्तिगत सलाह नहीं।",
                "tags": ["finance"],
                "scenes": [
                    {"narration": f"यह दृश्य नंबर {index} है।",
                     "visual_prompt": f"Original finance illustration {index}",
                     "badge": "FINANCE"}
                    for index in range(count)
                ],
            }
            with patch.object(bot, "gemini_json", return_value=payload) as model:
                script = bot.generate_script({"topic": "बचत"}, mode)
            self.assertEqual(len(script["scenes"]), count)
            self.assertIn(f"exactly {count} scenes", model.call_args.args[0])

        short_payload = {
            "title": "कम दृश्य",
            "description": "वित्तीय शिक्षा।",
            "tags": [],
            "scenes": [
                {"narration": "एक दृश्य।", "visual_prompt": "finance"}
                for _ in range(7)
            ],
        }
        with patch.object(bot, "gemini_json", return_value=short_payload):
            with self.assertRaisesRegex(RuntimeError, "exactly 14"):
                bot.generate_script({"topic": "बचत"}, "short")

    def test_telegram_approval_poll_survives_transient_network_error(self):
        with patch.object(bot, "TELEGRAM_BOT_TOKEN", "test-token"), \
             patch.object(bot, "APPROVAL_TIMEOUT_SECONDS", 10), \
             patch.object(bot.time, "sleep"), \
             patch.object(bot, "telegram_api", side_effect=[ConnectionResetError("temporary reset"), []]) as api, \
             patch.object(bot.time, "time", side_effect=lambda: 0 if api.call_count < 2 else 11):
            decision = bot.wait_for_approval("job123", 55)
        self.assertEqual(decision, "pending")
        self.assertEqual(api.call_count, 2)

    def test_analytics_duration_parser(self):
        self.assertEqual(analytics_report.duration_seconds("PT1H2M3S"), 3723)
        self.assertEqual(analytics_report.duration_seconds("PT2M45S"), 165)
        self.assertEqual(analytics_report.duration_seconds("PT4M"), 240)

    def test_seo_agent_optimizes_metadata_with_model_output(self):
        source = {"title": "Old title", "description": "Old description", "tags": ["old"]}
        optimized = SEOAgent().optimize(
            source,
            lambda prompt: {
                "title": "नया उपयोगी हिंदी शीर्षक",
                "description": "वित्तीय शिक्षा के लिए सामान्य जानकारी। यह व्यक्तिगत सलाह नहीं है।",
                "tags": ["personal finance", "Hindi finance", "saving"],
            },
        )
        self.assertEqual(optimized["seo_status"], "optimized")
        self.assertEqual(len(optimized["tags"]), 3)

    def test_topic_strategy_uses_only_matching_competitor_format_signals(self):
        prompts = []
        result = TopicStrategyAgent().select(
            {"source": "test", "videos": [
                {"title": "Short finance tip", "format": "short"},
                {"title": "Long finance deep dive", "format": "long"},
            ]},
            fallback=lambda: {"topic": "Unique Hindi finance topic"},
            generate_json=lambda prompt: (prompts.append(prompt) or {
                "topic": "Emergency fund ka sahi istemal",
                "angle": "Beginner guide",
                "audience": "Hindi viewers",
            }),
            mode="short",
        )
        self.assertEqual(result["mode_matched_competitor_videos"], 1)
        self.assertIn("Short finance tip", prompts[0])
        self.assertNotIn("Long finance deep dive", prompts[0])

    def test_topic_strategy_rejects_recent_duplicate_and_retries(self):
        agent = TopicStrategyAgent()
        outputs = iter([
            {"topic": "Emergency fund kya hota hai aur kitna hona chahiye"},
            {"topic": "UPI payment fraud se bachne ke practical tareeke"},
        ])
        calls = []
        def generate(prompt):
            calls.append(prompt)
            return next(outputs)
        result = agent.select(
            {"source": "test", "videos": [],
             "topic_history": [{"topic": "Emergency fund kya hota hai aur kitna hona chahiye"}]},
            fallback=lambda: {"topic": "Safe fallback topic"},
            generate_json=generate,
            mode="short",
        )
        self.assertEqual(result["topic"], "UPI payment fraud se bachne ke practical tareeke")
        self.assertEqual(result["duplicate_check"], "passed")
        self.assertEqual(len(calls), 2)
        self.assertIn("Recently used topics", calls[0])

    def test_topic_strategy_does_not_copy_competitor_title(self):
        agent = TopicStrategyAgent()
        outputs = iter([
            {"topic": "Credit card ka smart aur safe use"},
            {"topic": "घर के मासिक खर्च का बजट कैसे बनाएं"},
        ])
        result = agent.select(
            {"source": "test", "videos": [{"title": "Credit card ka smart aur safe use"}]},
            fallback=lambda: {"topic": "Safe fallback topic"},
            generate_json=lambda prompt: next(outputs),
            mode="long",
        )
        self.assertEqual(result["topic"], "घर के मासिक खर्च का बजट कैसे बनाएं")
        self.assertEqual(result["duplicate_check"], "passed")

    def test_topic_strategy_rejects_close_hindi_paraphrase(self):
        self.assertTrue(TopicStrategyAgent._is_duplicate(
            "UPI payment fraud se bachne ke practical tareeke",
            ["UPI fraud se bachne ke tarike"],
        ))

    def test_topic_strategy_uses_curated_fallback_if_model_and_dynamic_fallback_fail(self):
        result = TopicStrategyAgent().select(
            {"source": "offline", "videos": [],
             "topic_history": ["घर के मासिक खर्च का बजट कैसे बनाएं"]},
            fallback=lambda: (_ for _ in ()).throw(RuntimeError("Gemini unavailable")),
            generate_json=lambda prompt: (_ for _ in ()).throw(RuntimeError("Gemini unavailable")),
            mode="short",
        )
        self.assertEqual(result["duplicate_check"], "passed_fallback")
        self.assertTrue(result["topic"])
        self.assertNotEqual(result["topic"], "घर के मासिक खर्च का बजट कैसे बनाएं")

    def test_topic_strategy_uses_fallback_on_bad_model_output(self):
        agent = TopicStrategyAgent()
        fallback = lambda: {"topic": "Emergency fund basics"}
        result = agent.select(
            {"source": "test", "videos": []},
            fallback=fallback,
            generate_json=lambda prompt: {"topic": ""},
            mode="long",
        )
        self.assertEqual(result["topic"], "Emergency fund basics")

    def test_main_requires_explicit_telegram_approver_user_id(self):
        with patch.object(bot, "GEMINI_API_KEY", "test-gemini-key"), \
             patch.object(bot, "TELEGRAM_BOT_TOKEN", "test-telegram-token"), \
             patch.object(bot, "TELEGRAM_CHAT_ID", "-1001234567890"), \
             patch.object(bot, "TELEGRAM_APPROVER_ID", ""), \
             patch.object(bot, "VIDEO_MODE", "short"):
            with self.assertRaisesRegex(RuntimeError, "explicit authorized approver user ID"):
                asyncio.run(bot.main())

    def test_main_fails_fast_if_upload_enabled_without_youtube_oauth(self):
        with patch.object(bot, "GEMINI_API_KEY", "test-gemini-key"), \
             patch.object(bot, "TELEGRAM_BOT_TOKEN", "test-telegram-token"), \
             patch.object(bot, "TELEGRAM_CHAT_ID", "-1001234567890"), \
             patch.object(bot, "TELEGRAM_APPROVER_ID", "123456789"), \
             patch.object(bot, "YOUTUBE_TOKEN_JSON", ""), \
             patch.object(bot, "ENABLE_YOUTUBE_UPLOAD", True), \
             patch.object(bot, "VIDEO_MODE", "short"):
            with self.assertRaisesRegex(RuntimeError, "requires YOUTUBE_TOKEN_JSON"):
                asyncio.run(bot.main())

    def test_scene_visual_agent_owns_and_records_artwork_handoff(self):
        context = JobContext("scene-agent-test", "short")
        class FakeImage:
            size = (1080, 1920)
        expected = (FakeImage(), "cloudflare_workers_ai")
        provider = SceneVisualAgent().bind_artwork_provider(
            context, lambda scene, index, width, height: expected
        )
        result = provider({"visual_prompt": "saving"}, 0, 1080, 1920)
        self.assertIs(result, expected)
        self.assertEqual(context.stages[-1]["agent"], "scene_visuals")
        self.assertEqual(context.stages[-1]["status"], "completed")

    def test_voice_sound_agent_owns_and_records_async_audio_handoff(self):
        context = JobContext("voice-agent-test", "short")
        calls = []
        async def generator(text, path):
            calls.append((text, path))
            Path(path).write_bytes(b"valid-test-audio" * 100)
        bound = VoiceSoundAgent().bind_voice_generator(context, generator)
        with tempfile.TemporaryDirectory() as directory:
            audio_path = str(Path(directory) / "voice.mp3")
            result = asyncio.run(bound("हिंदी narration", audio_path))
        self.assertIsNone(result)
        self.assertEqual(calls, [("हिंदी narration", audio_path)])
        self.assertEqual(context.stages[-1]["agent"], "voice_sound")
        self.assertEqual(context.stages[-1]["status"], "completed")

    def test_orchestrator_runs_and_records_stages(self):
        context = JobContext("test-job", "short")
        async def render(script):
            return ("test.mp4", ["test_artwork"])
        result = asyncio.run(Orchestrator().execute(
            context=context,
            research_fn=lambda: {"source": "test", "videos": [], "limitations": []},
            topic_fn=lambda research: {"topic": "Test topic"},
            script_fn=lambda topic: {
                "title": "Test", "description": "Description", "tags": [],
                "scenes": [
                    {"narration": f"हिंदी में दृश्य {index + 1}।",
                     "visual_prompt": f"Finance illustration {index + 1}"}
                    for index in range(14)
                ],
            },
            render_fn=render,
            qc_fn=lambda rendered: {"passed": True},
        ))
        self.assertTrue(result["qc"]["passed"])
        self.assertEqual(
            [stage["agent"] for stage in context.stages],
            ["quality_improvement_director", "competitor_research", "topic_strategy",
             "hindi_scriptwriter", "seo_metadata", "video_editor", "quality_control"],
        )
        self.assertTrue(all(stage["status"] == "completed" for stage in context.stages))



    def test_failed_pipeline_finalizer_persists_agent_health_report(self):
        context = JobContext("failed-finalizer", "short")
        orchestrator = type("OrchestratorStub", (), {
            "health": AgentHealthRepairAgent()
        })()
        job = {"job_id": "failed-finalizer", "status": "running"}
        with patch.object(bot, "save_job") as persist:
            result = bot.finalize_job_record(job, orchestrator, context, "failed-finalizer")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["agent_health"]["status"], "needs_attention")
        self.assertIn("agent_health", result)
        persist.assert_called_once_with(result)

    def test_save_job_keeps_per_job_record_and_latest_pointer(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(bot, "DATA_DIR", Path(directory)):
                bot.save_job({"job_id": "job-unique-1", "status": "pending_approval"})
            self.assertTrue((Path(directory) / "job-unique-1.json").is_file())
            self.assertTrue((Path(directory) / "last_job.json").is_file())

    def test_scriptwriter_rejects_missing_scene_narration_and_visual_prompt(self):
        valid = {
            "title": "शीर्षक", "description": "विवरण", "tags": [],
            "scenes": [{"narration": "यह एक दृश्य है।", "visual_prompt": "A scene"}],
        }
        self.assertIs(ScriptwritingAgent.validate_script(valid), valid)
        invalid = {**valid, "scenes": [{"narration": "", "visual_prompt": "A scene"}]}
        with self.assertRaisesRegex(ValueError, "missing Hindi narration"):
            ScriptwritingAgent.validate_script(invalid)

    def test_scriptwriter_enforces_mode_specific_scene_count(self):
        topic = {"topic": "बचत की योजना"}
        def short_script(_):
            return {
                "title": "बचत", "description": "सामान्य जानकारी", "tags": [],
                "scenes": [
                    {"narration": f"दृश्य {i}", "visual_prompt": f"Scene {i}"}
                    for i in range(13)
                ],
            }
        with self.assertRaisesRegex(ValueError, "exactly 14 scenes"):
            ScriptwritingAgent().generate(topic, short_script, "short")

    def test_thumbnail_agent_requires_a_real_nonempty_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "thumb.jpg"
            path.write_bytes(b"image" * 300)
            self.assertEqual(ThumbnailAgent.validate_thumbnail(path), path)
            path.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "suspiciously small"):
                ThumbnailAgent.validate_thumbnail(path)

    def test_video_editor_rejects_invalid_render_handoff(self):
        self.assertEqual(
            VideoEditorAgent.validate_render_output(("video.mp4", ["fallback"])),
            ("video.mp4", ["fallback"]),
        )
        with self.assertRaisesRegex(ValueError, "no video path"):
            VideoEditorAgent.validate_render_output(("", []))

    def test_qc_and_telegram_agents_reject_invalid_outputs(self):
        with self.assertRaisesRegex(RuntimeError, "rejected"):
            QualityControlAgent.validate_report({"passed": False})
        with self.assertRaisesRegex(ValueError, "media metadata"):
            QualityControlAgent.validate_report({"video": "output.mp4"})
        with self.assertRaisesRegex(ValueError, "unknown decision"):
            TelegramApprovalAgent.await_decision(lambda: "maybe")

    def test_supervisor_retries_transient_agent_failure_and_records_recovery(self):
        context = JobContext("supervisor-retry", "short")
        agent = Agent()
        agent.name = "test_agent"
        attempts = {"count": 0}
        def flaky():
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise TimeoutError("temporary provider outage")
            return "recovered-output"
        result = AgentHealthRepairAgent(retries=1).run(agent, context, flaky)
        self.assertEqual(result, "recovered-output")
        self.assertEqual(attempts["count"], 2)
        self.assertTrue(any(x["agent"] == "agent_health_repair" and
                            x["status"] == "recovered" for x in context.stages))

    def test_supervisor_uses_explicit_safe_fallback_after_retry_exhaustion(self):
        context = JobContext("supervisor-fallback", "short")
        agent = Agent()
        agent.name = "test_agent"
        result = AgentHealthRepairAgent(retries=1).run(
            agent, context,
            lambda: (_ for _ in ()).throw(ConnectionError("provider offline")),
            fallback=lambda: "safe-fallback",
        )
        self.assertEqual(result, "safe-fallback")
        self.assertTrue(any(x["agent"] == "test_agent" and
                            x["status"] == "recovered" for x in context.stages))

    def test_agent_health_audit_flags_missing_specialists(self):
        context = JobContext("health-audit", "short")
        context.record("competitor_research", "completed")
        report = AgentHealthRepairAgent().audit(context)
        self.assertEqual(report["status"], "needs_attention")
        self.assertIn("scene_visuals", report["issues"])
        self.assertIn("telegram_approval", report["issues"])

    def test_agent_health_audit_rejects_missing_required_artifact(self):
        context = JobContext("health-output-contract", "short")
        for name in (
            "competitor_research", "topic_strategy", "hindi_scriptwriter",
            "seo_metadata", "scene_visuals", "voice_sound", "video_editor",
            "thumbnail", "quality_control", "telegram_approval",
        ):
            context.record(name, "completed")
        context.data.update({
            "competitor_research": {"videos": []},
            "topic": {"topic": "budgeting"},
            "script": {"title": "Budget", "scenes": [{"text": "x"}]},
            "rendered": ("video.mp4", []),
            "qc": {"passed": True},
            "telegram_decision": "approved",
            # thumbnail intentionally omitted to simulate a broken handoff
        })
        report = AgentHealthRepairAgent().audit(context)
        self.assertEqual(report["status"], "needs_attention")
        self.assertEqual(report["agents"]["thumbnail"]["status"], "invalid_output")
        self.assertIn("thumbnail", report["issues"])
        self.assertEqual(report["output_contracts_checked"], 7)


    def test_async_supervisor_does_not_retry_non_idempotent_render(self):
        context = JobContext("supervisor-non-idempotent", "short")
        agent = Agent()
        agent.name = "video_editor"
        calls = {"count": 0}

        async def render():
            calls["count"] += 1
            raise RuntimeError("render failed after creating partial output")

        with self.assertRaisesRegex(RuntimeError, "partial output"):
            asyncio.run(AgentHealthRepairAgent(retries=2).arun(
                agent, context, render, retry_safe=False
            ))
        self.assertEqual(calls["count"], 1)
        self.assertTrue(any(
            item.get("agent") == "agent_health_repair"
            and item.get("status") == "repair_failed"
            for item in context.stages
        ))

if __name__ == "__main__":
    unittest.main()