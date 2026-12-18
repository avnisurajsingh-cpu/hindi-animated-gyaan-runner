"""Role-based multi-agent orchestration for the Hindi finance video pipeline.

Agents are deliberately small, independently testable stage owners. They share a
job context and append structured stage records so failures are attributable.
Competitor discovery uses public YouTube RSS feeds for configured channel IDs;
it never pretends to know private CTR, impressions, or retention.
"""
from __future__ import annotations

import json
import inspect
import logging
import os
import time
from datetime import datetime, timezone
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Callable

from agent_supervisor import AgentHealthRepairAgent
from continuous_improvement import ContinuousImprovementEngine

log = logging.getLogger("yt-finance-agents")

# Public Hindi finance channels used as an initial comparison set. Override with
# COMPETITOR_CHANNEL_IDS when the channel strategy changes.
DEFAULT_COMPETITOR_CHANNEL_IDS = [
    "UCVOTBwF0vnSxMRIbfSE_K_g",  # Labour Law Advisor
    "UCwVEhEzsjLym_u1he4XWFkg",  # Finance With Sharan
    "UCPgfM-dk3XAb4T3DtT6Nwsw",  # CA Rahul Malodia
    "UCsUNye3mMDmKjY7IlaqeukA",  # Hindi Financial Education
]


@dataclass
class JobContext:
    job_id: str
    mode: str
    data: dict[str, Any] = field(default_factory=dict)
    stages: list[dict[str, Any]] = field(default_factory=list)

    def record(self, name: str, status: str, **details: Any) -> None:
        self.stages.append({
            "agent": name, "status": status,
            "at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            **details,
        })


class Agent:
    name = "agent"

    async def arun(self, context: JobContext, operation: Callable[[], Any]) -> Any:
        started = time.monotonic()
        try:
            result = operation()
            if inspect.isawaitable(result):
                result = await result
            context.record(self.name, "completed", elapsed_seconds=round(time.monotonic() - started, 2))
            return result
        except Exception as exc:
            context.record(self.name, "failed", error=type(exc).__name__, elapsed_seconds=round(time.monotonic() - started, 2))
            raise

    def run(self, context: JobContext, operation: Callable[[], Any]) -> Any:
        started = time.monotonic()
        try:
            result = operation()
            context.record(self.name, "completed",
                           elapsed_seconds=round(time.monotonic() - started, 2))
            return result
        except Exception as exc:
            context.record(self.name, "failed", error=type(exc).__name__,
                           elapsed_seconds=round(time.monotonic() - started, 2))
            raise


class CompetitorResearchAgent(Agent):
    name = "competitor_research"

    def research(self) -> dict[str, Any]:
        """Collect recent public titles/dates from configured public channel feeds."""
        api_key = os.getenv("YOUTUBE_DATA_API_KEY", "").strip()
        configured = os.getenv("COMPETITOR_CHANNEL_IDS", "").strip()
        channel_ids = (
            [value.strip() for value in configured.split(",") if value.strip()]
            if configured else ([] if api_key else list(DEFAULT_COMPETITOR_CHANNEL_IDS))
        )
        videos: list[dict[str, Any]] = []
        failures: list[str] = []
        if not channel_ids and api_key:
            try:
                query = urllib.parse.urlencode({
                    "part": "snippet", "type": "channel", "q": "Hindi personal finance education India",
                    "maxResults": 10, "order": "relevance", "key": api_key,
                })
                request = urllib.request.Request(
                    "https://www.googleapis.com/youtube/v3/search?" + query,
                    headers={"User-Agent": "HindiFinanceResearch/1.0"},
                )
                with urllib.request.urlopen(request, timeout=20) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                channel_ids = [
                    item.get("id", {}).get("channelId", "")
                    for item in payload.get("items", [])
                    if item.get("id", {}).get("channelId")
                ]
            except Exception as exc:
                status = getattr(exc, "code", None)
                label = f"HTTP_{status}" if isinstance(status, int) else type(exc).__name__
                failures.append("Automatic competitor discovery failed (" + label + ").")
            if not channel_ids:
                # Preserve free RSS research if YouTube API search is unavailable,
                # quota-limited, or returns no channels.
                channel_ids = list(DEFAULT_COMPETITOR_CHANNEL_IDS)
                failures.append(
                    "Automatic competitor discovery returned no channels; "
                    "using the default public RSS channel set."
                )
        for channel_id in channel_ids[:20]:
            url = "https://www.youtube.com/feeds/videos.xml?channel_id=" + urllib.parse.quote(channel_id)
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "HindiFinanceResearch/1.0"}
                )
                with urllib.request.urlopen(request, timeout=15) as response:
                    root = ET.fromstring(response.read())
                ns = {"atom": "http://www.w3.org/2005/Atom",
                      "yt": "http://www.youtube.com/xml/schemas/2015"}
                for entry in root.findall("atom:entry", ns)[:15]:
                    videos.append({
                        "channel_id": channel_id,
                        "title": (entry.findtext("atom:title", default="", namespaces=ns))[:250],
                        "video_id": entry.findtext("yt:videoId", default="", namespaces=ns),
                        "published": entry.findtext("atom:published", default="", namespaces=ns),
                        "duration_seconds": None,
                        "format": "unknown",
                    })
            except Exception as exc:
                failures.append(f"{channel_id}: {type(exc).__name__}")
        videos.sort(key=lambda item: item.get("published", ""), reverse=True)
        fetched_at_utc = datetime.now(timezone.utc).isoformat()
        metric_source = "rss_titles_dates_only"
        if api_key and videos:
            try:
                ids = [v["video_id"] for v in videos if v.get("video_id")]
                metrics = {}
                for offset in range(0, len(ids), 50):
                    query = urllib.parse.urlencode({
                        "part": "statistics,contentDetails", "id": ",".join(ids[offset:offset + 50]),
                        "key": api_key,
                    })
                    request = urllib.request.Request(
                        "https://www.googleapis.com/youtube/v3/videos?" + query,
                        headers={"User-Agent": "HindiFinanceResearch/1.0"},
                    )
                    with urllib.request.urlopen(request, timeout=20) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                    for item in payload.get("items", []):
                        stats = item.get("statistics", {})
                        duration = item.get("contentDetails", {}).get("duration", "")
                        duration_match = __import__("re").fullmatch(
                            r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration
                        )
                        duration_seconds = (
                            int(duration_match.group(1) or 0) * 3600
                            + int(duration_match.group(2) or 0) * 60
                            + int(duration_match.group(3) or 0)
                        ) if duration_match else None
                        metrics[item["id"]] = {
                            "views": int(stats.get("viewCount", 0)),
                            "likes": int(stats.get("likeCount", 0)),
                            "comments": int(stats.get("commentCount", 0)),
                            "duration_seconds": duration_seconds,
                            "format": (
                                "short" if duration_seconds is not None and duration_seconds <= 180
                                else "long" if duration_seconds is not None else "unknown"
                            ),
                        }
                per_channel = {}
                for video in videos:
                    stats = metrics.get(video.get("video_id"), {})
                    video.update(stats)
                    per_channel.setdefault(
                        (video["channel_id"], video.get("format", "unknown")), []
                    ).append(stats.get("views", 0))
                for video in videos:
                    values = per_channel.get(
                        (video["channel_id"], video.get("format", "unknown")), []
                    )
                    average = sum(values) / len(values) if values else 0
                    video["channel_recent_average_views"] = round(average)
                    video["views_vs_recent_channel_average"] = (
                        round(video.get("views", 0) / average, 2) if average else None
                    )
                    try:
                        published = datetime.fromisoformat(
                            video["published"].replace("Z", "+00:00")
                        )
                        age_days = max(1 / 24, (datetime.now(timezone.utc) - published).total_seconds() / 86400)
                        video["views_per_day"] = round(video.get("views", 0) / age_days, 2)
                    except (KeyError, ValueError, TypeError):
                        video["views_per_day"] = None
                metric_source = "youtube_data_api_public_statistics"
            except Exception as exc:
                failures.append("Public YouTube metrics unavailable (" + type(exc).__name__ + ").")

        limitations = [
            "Public counters and metadata only; CTR, impressions and audience retention are unavailable.",
            "Recent-upload averages are directional small-sample baselines, not full-channel benchmarks.",
        ]
        if not channel_ids:
            limitations.append("No competitor channels were discovered or configured; feed is empty.")
        if not api_key:
            limitations.append("YOUTUBE_DATA_API_KEY is not configured; only public RSS titles and dates are available.")
        return {
            "source": metric_source,
            "fetched_at_utc": fetched_at_utc,
            "configured_channels": len(channel_ids),
            "videos": videos,
            "failures": failures,
            "limitations": limitations,
        }


class TopicStrategyAgent(Agent):
    name = "topic_strategy"

    SAFE_FALLBACK_TOPICS = [
        "घर के मासिक खर्च का बजट कैसे बनाएं",
        "बैंक खाते में न्यूनतम बैलेंस के नियम समझें",
        "UPI भुगतान करते समय सुरक्षा के जरूरी तरीके",
        "महंगाई आपकी बचत की असली कीमत कैसे घटाती है",
        "नौकरी शुरू करने वालों के लिए पहली सैलरी की योजना",
        "पर्सनल लोन की कुल लागत कैसे समझें",
        "टर्म इंश्योरेंस और हेल्थ इंश्योरेंस का अंतर",
        "बचत खाते और फिक्स्ड डिपॉजिट की बुनियादी तुलना",
    ]

    @staticmethod
    def _tokens(value: str) -> set[str]:
        import re
        import unicodedata
        normalized = unicodedata.normalize("NFKC", str(value or "")).casefold()
        return {token for token in re.findall(r"[\w\u0900-\u097f]+", normalized)
                if len(token) > 1}

    @classmethod
    def _is_duplicate(cls, candidate: str, previous_topics: list[str]) -> bool:
        candidate_tokens = cls._tokens(candidate)
        if not candidate_tokens:
            return True
        for previous in previous_topics:
            previous_tokens = cls._tokens(previous)
            if not previous_tokens:
                continue
            overlap = len(candidate_tokens & previous_tokens)
            union = len(candidate_tokens | previous_tokens)
            similarity = overlap / union if union else 0
            containment = overlap / min(len(candidate_tokens), len(previous_tokens))
            if similarity >= 0.62 or containment >= 0.82:
                return True
        return False

    def select(self, research: dict[str, Any], fallback: Callable[[], dict[str, Any]],
               generate_json: Callable[[str], dict[str, Any]], mode: str = "short") -> dict[str, Any]:
        videos = research.get("videos", [])
        competitor_titles = [v["title"] for v in videos[:50] if v.get("title")]
        mode_videos = [v for v in videos if v.get("format") in (mode, "unknown")]
        competitor_signals = [{k: v.get(k) for k in ("title", "published", "format", "duration_seconds", "views", "likes", "comments", "views_per_day", "views_vs_recent_channel_average")} for v in mode_videos[:50]]
        own_analytics = research.get("own_channel_analytics", {})
        previous_topics = [
            str(item.get("topic", "")) if isinstance(item, dict) else str(item)
            for item in research.get("topic_history", [])
        ]
        previous_topics = [topic for topic in previous_topics if topic.strip()]
        prompt = f"""
You are a Hindi personal-finance YouTube topic strategist.
Choose ONE original, useful, high-curiosity topic for a {mode} video.
Public competitor video signals (titles and only when available public metrics; do not copy):
{json.dumps(competitor_signals, ensure_ascii=False)}
Recent public performance of our own channel (if available):
{json.dumps(own_analytics, ensure_ascii=False)}
Recently used topics — DO NOT repeat or closely rephrase:
{json.dumps(previous_topics[-100:], ensure_ascii=False)}
Use our own strong/weak formats to guide experiments, but don't overfit to a small sample.
If the competitor list is empty, state that competitor evidence is unavailable and choose
from evergreen beginner finance education. Do not claim view/CTR/retention data.
Return JSON only: {{"topic":"...","angle":"...","audience":"...","why_useful":"...","competitor_signal":"..."}}
Avoid guaranteed returns, stock picks, fabricated statistics and personalized advice.
"""
        try:
            selected = generate_json(prompt)
            topic = str(selected.get("topic", "")).strip()
            if len(topic) < 8:
                raise ValueError("Topic strategy returned an invalid topic")
            if self._is_duplicate(topic, previous_topics):
                selected = generate_json(prompt + "\nThe last suggestion duplicated topic history. Generate a distinctly different topic now.")
                topic = str(selected.get("topic", "")).strip()
            if len(topic) < 8 or self._is_duplicate(topic, previous_topics):
                raise ValueError("Topic strategy returned a duplicate or invalid topic after retry")
            if self._is_duplicate(topic, competitor_titles):
                selected = generate_json(prompt + "\nDo not copy or closely paraphrase any competitor title. Choose a distinct educational angle.")
                topic = str(selected.get("topic", "")).strip()
            if len(topic) < 8 or self._is_duplicate(topic, previous_topics) or self._is_duplicate(topic, competitor_titles):
                raise ValueError("Topic is duplicate or too close to recent competitor content")
            return {**selected, "topic": topic,
                    "research_source": research.get("source", "none"),
                    "competitor_videos_considered": len(competitor_titles),
                    "mode_matched_competitor_videos": len(mode_videos),
                    "duplicate_check": "passed",
                    "topic_history_checked": len(previous_topics)}
        except Exception as exc:
            log.warning("Topic strategy agent failed validation; using safe fallback (%s)", type(exc).__name__)
            candidates = []
            try:
                candidates.append(str((fallback() or {}).get("topic", "")).strip())
            except Exception:
                log.warning("Dynamic topic fallback unavailable; using curated topics")
            candidates.extend(self.SAFE_FALLBACK_TOPICS)
            topic = next((candidate for candidate in candidates
                          if len(candidate) >= 8
                          and not self._is_duplicate(candidate, previous_topics)
                          and not self._is_duplicate(candidate, competitor_titles)), "")
            if not topic:
                raise RuntimeError("No unique safe topic available; refusing duplicate topic generation")
            return {"topic": topic,
                    "angle": "Practical beginner-friendly explanation",
                    "audience": "Hindi viewers",
                    "research_source": research.get("source", "none"),
                    "competitor_videos_considered": len(competitor_titles),
                    "mode_matched_competitor_videos": len(mode_videos),
                    "duplicate_check": "passed_fallback",
                    "topic_history_checked": len(previous_topics)}


class ScriptwritingAgent(Agent):
    name = "hindi_scriptwriter"

    @staticmethod
    def validate_script(script: dict[str, Any]) -> dict[str, Any]:
        """Reject incomplete scripts before they reach artwork or rendering."""
        if not isinstance(script, dict):
            raise TypeError("Scriptwriter must return a JSON object")
        if not str(script.get("title", "")).strip():
            raise ValueError("Script is missing a title")
        if not str(script.get("description", "")).strip():
            raise ValueError("Script is missing a description")
        scenes = script.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise ValueError("Script must contain at least one scene")
        for index, scene in enumerate(scenes):
            if not isinstance(scene, dict):
                raise ValueError(f"Scene {index + 1} must be an object")
            if not str(scene.get("narration", "")).strip():
                raise ValueError(f"Scene {index + 1} is missing Hindi narration")
            if not str(scene.get("visual_prompt", "")).strip():
                raise ValueError(f"Scene {index + 1} is missing a visual prompt")
        tags = script.get("tags", [])
        if not isinstance(tags, list):
            raise ValueError("Script tags must be a list")
        return script

    def generate(self, topic: dict[str, Any],
                 generator: Callable[[dict[str, Any]], dict[str, Any]],
                 mode: str = "short") -> dict[str, Any]:
        if not isinstance(topic, dict) or not str(topic.get("topic", "")).strip():
            raise ValueError("Scriptwriter requires a validated topic")
        if mode not in ("short", "long"):
            raise ValueError("Scriptwriter mode must be short or long")
        script = self.validate_script(generator(topic))
        expected_scenes = 14 if mode == "short" else 48
        if len(script["scenes"]) != expected_scenes:
            raise ValueError(
                f"{mode} script must contain exactly {expected_scenes} scenes; "
                f"received {len(script['scenes'])}"
            )
        return script


class SceneVisualAgent(Agent):
    name = "scene_visuals"

    def bind_artwork_provider(self, context: JobContext, provider: Callable[..., Any]) -> Callable[..., Any]:
        """Return a sync provider wrapper that records each real scene-artwork handoff."""
        def bound(*args: Any, **kwargs: Any) -> Any:
            def generate_and_validate():
                call_args = list(args)
                call_kwargs = dict(kwargs)
                directives = [
                    item["instruction"] for item in context.data.get("improvement_directives", [])
                    if isinstance(item, dict) and "scene_visuals" in item.get("agents", [])
                ]
                if directives and call_args and isinstance(call_args[0], dict):
                    scene = dict(call_args[0])
                    original_prompt = str(scene.get("visual_prompt", "")).strip()
                    scene["visual_prompt"] = original_prompt + "\n\nQUALITY IMPROVEMENT REQUIREMENTS:\n- " + "\n- ".join(directives)
                    call_args[0] = scene
                result = provider(*call_args, **call_kwargs)
                if not isinstance(result, (tuple, list)) or len(result) != 2:
                    raise ValueError("Scene artwork provider must return (image, source)")
                image, source = result
                if not hasattr(image, "size") or not str(source).strip():
                    raise ValueError("Scene artwork is missing image dimensions or source metadata")
                if len(args) >= 4 and tuple(image.size) != (int(args[2]), int(args[3])):
                    raise ValueError("Scene artwork dimensions do not match the requested frame")
                return result

            try:
                return self.run(context, generate_and_validate)
            except Exception as first_error:
                context.record("agent_health_repair", "repair_attempt",
                               target=self.name, attempt=1,
                               error=type(first_error).__name__)
                try:
                    result = self.run(context, generate_and_validate)
                    context.record("agent_health_repair", "recovered",
                                   target=self.name, repair="provider_retry")
                    return result
                except Exception as retry_error:
                    context.record("agent_health_repair", "repair_failed",
                                   target=self.name,
                                   error=type(retry_error).__name__)
                    raise
        return bound


class VoiceSoundAgent(Agent):
    name = "voice_sound"

    def bind_voice_generator(self, context: JobContext, generator: Callable[..., Any]) -> Callable[..., Any]:
        """Return an async voice wrapper that records completion/failure per narration."""
        async def bound(*args: Any, **kwargs: Any) -> Any:
            async def generate_and_validate():
                call_kwargs = dict(kwargs)
                directives = [
                    item["instruction"] for item in context.data.get("improvement_directives", [])
                    if isinstance(item, dict) and "voice_sound" in item.get("agents", [])
                ]
                if directives and "quality_directives" in inspect.signature(generator).parameters:
                    call_kwargs["quality_directives"] = directives
                result = generator(*args, **call_kwargs)
                if inspect.isawaitable(result):
                    result = await result
                output_path = kwargs.get("path") or (args[1] if len(args) > 1 else None)
                if output_path is None or not os.path.isfile(output_path):
                    raise FileNotFoundError("Hindi voice generator did not create its output file")
                if os.path.getsize(output_path) <= 1024:
                    raise ValueError("Hindi voice output is empty or suspiciously small")
                return result

            try:
                return await self.arun(context, generate_and_validate)
            except Exception as first_error:
                context.record("agent_health_repair", "repair_attempt",
                               target=self.name, attempt=1,
                               error=type(first_error).__name__)
                try:
                    result = await self.arun(context, generate_and_validate)
                    context.record("agent_health_repair", "recovered",
                                   target=self.name, repair="voice_provider_retry")
                    return result
                except Exception as retry_error:
                    context.record("agent_health_repair", "repair_failed",
                                   target=self.name,
                                   error=type(retry_error).__name__)
                    raise
        return bound


class VideoEditorAgent(Agent):
    name = "video_editor"

    @staticmethod
    def validate_render_output(rendered: Any) -> Any:
        """Validate the renderer hand-off without repeating a non-idempotent render."""
        if not isinstance(rendered, (tuple, list)) or len(rendered) != 2:
            raise ValueError("Renderer must return (video_path, artwork_sources)")
        video_path, artwork_sources = rendered
        if video_path is None or not str(video_path).strip():
            raise ValueError("Renderer returned no video path")
        if not isinstance(artwork_sources, (list, tuple)):
            raise ValueError("Renderer artwork sources must be a list")
        return rendered


class ThumbnailAgent(Agent):
    name = "thumbnail"

    @staticmethod
    def validate_thumbnail(path: Any) -> Any:
        if path is None or not str(path).strip():
            raise ValueError("Thumbnail generation returned no file path")
        if not os.path.isfile(path):
            raise FileNotFoundError("Thumbnail output file does not exist")
        if os.path.getsize(path) < 1000:
            raise ValueError("Thumbnail output is empty or suspiciously small")
        return path


class SEOAgent(Agent):
    name = "seo_metadata"

    def optimize(self, script: dict[str, Any],
                 generate_json: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
        prompt = f"""
Act as a Hindi YouTube SEO editor for original personal-finance education.
Improve discoverability without clickbait or unsupported claims.
Current script metadata:
{json.dumps({k: script.get(k) for k in ("title", "description", "tags")}, ensure_ascii=False)}
Return JSON only with title (under 95 characters), description (clear Hindi, include
a short educational disclaimer), and 8-15 relevant Hindi/English tags.
Do not add guaranteed returns, stock recommendations or fabricated numbers.
"""
        try:
            data = generate_json(prompt)
            title = str(data.get("title", "")).strip()[:95]
            description = str(data.get("description", "")).strip()
            tags = [str(tag).strip()[:30] for tag in data.get("tags", [])
                    if str(tag).strip()][:15]
            if not title or not description or len(tags) < 3:
                raise ValueError("SEO model output failed metadata validation")
            return {**script, "title": title, "description": description,
                    "tags": tags, "seo_status": "optimized"}
        except Exception as exc:
            log.warning("SEO agent retained scriptwriter metadata (%s)", type(exc).__name__)
            return {**script, "seo_status": "fallback"}


class QualityControlAgent(Agent):
    name = "quality_control"

    @staticmethod
    def validate_report(report: Any) -> dict[str, Any]:
        if not isinstance(report, dict) or not report:
            raise ValueError("Quality control must return a non-empty report")
        if report.get("passed") is False:
            raise RuntimeError("Quality control rejected the rendered video")
        # Unit/integration adapters may return an explicit pass flag. Production
        # reports must carry the technical metadata emitted by ffprobe_check().
        if report.get("passed") is True:
            return report
        media = report.get("media")
        required = {
            "duration_seconds", "width", "height", "fps",
            "pixel_format", "audio_codec",
        }
        if not isinstance(media, dict) or not required.issubset(media):
            missing = sorted(required - set(media or {}))
            raise ValueError("QC report is missing required media metadata: " + ", ".join(missing))
        return report


class TelegramApprovalAgent(Agent):
    name = "telegram_approval"

    @staticmethod
    def send_preview(operation: Callable[[], Any]) -> int:
        message_id = operation()
        if not isinstance(message_id, int) or message_id <= 0:
            raise ValueError("Telegram preview did not return a valid message ID")
        return message_id

    @staticmethod
    def await_decision(operation: Callable[[], Any]) -> str:
        decision = str(operation() or "").strip().lower()
        if decision not in ("approved", "rejected", "pending"):
            raise ValueError("Telegram approval returned an unknown decision")
        return decision


class AnalyticsAgent(Agent):
    name = "analytics_optimization"

    def collect_public_metrics(self, video_id: str) -> dict[str, Any]:
        api_key = os.getenv("YOUTUBE_DATA_API_KEY", "").strip()
        if not api_key:
            return {"status": "skipped", "reason": "YOUTUBE_DATA_API_KEY is not configured"}
        query = urllib.parse.urlencode({
            "part": "snippet,statistics", "id": video_id, "key": api_key,
        })
        request = urllib.request.Request(
            "https://www.googleapis.com/youtube/v3/videos?" + query,
            headers={"User-Agent": "HindiFinanceAnalytics/1.0"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        items = payload.get("items", [])
        if not items:
            return {"status": "unavailable", "reason": "Video metrics not returned"}
        item = items[0]
        stats = item.get("statistics", {})
        return {
            "status": "collected",
            "video_id": video_id,
            "title": item.get("snippet", {}).get("title", ""),
            "published_at": item.get("snippet", {}).get("publishedAt", ""),
            "views": int(stats.get("viewCount", 0)),
            "likes": int(stats.get("likeCount", 0)),
            "comments": int(stats.get("commentCount", 0)),
            "limitations": "Public counters only; CTR, impressions and audience retention require YouTube Analytics OAuth scope.",
        }


class Orchestrator:
    """Runs specialist stages in order and records each hand-off/result."""

    def __init__(self, improvement_history_path: str | None = None) -> None:
        self.improvement = ContinuousImprovementEngine(improvement_history_path)
        self.competitor = CompetitorResearchAgent()
        self.topic = TopicStrategyAgent()
        self.script = ScriptwritingAgent()
        self.scenes = SceneVisualAgent()
        self.voice = VoiceSoundAgent()
        self.editor = VideoEditorAgent()
        self.thumbnail = ThumbnailAgent()
        self.seo = SEOAgent()
        self.qc = QualityControlAgent()
        self.telegram = TelegramApprovalAgent()
        self.analytics = AnalyticsAgent()
        self.health = AgentHealthRepairAgent(retries=1)

    @staticmethod
    def _validate_seo(script: dict[str, Any]) -> bool:
        if not str(script.get("title", "")).strip() or not str(script.get("description", "")).strip():
            raise ValueError("SEO metadata requires a title and description")
        if not isinstance(script.get("tags", []), list):
            raise ValueError("SEO tags must be a list")
        return True

    async def execute(self, context: JobContext, research_fn: Callable[[], dict],
                topic_fn: Callable[[dict], dict], script_fn: Callable[[dict], dict],
                render_fn: Callable[[dict], Any], qc_fn: Callable[[Any], Any],
                seo_fn: Callable[[dict], dict] | None = None) -> dict:
        # Every run starts by loading the last run's evidence and accepted review feedback.
        self.improvement.prepare(context)
        research = self.health.run(self.competitor, context, research_fn)
        context.data["competitor_research"] = research
        topic = self.health.run(self.topic, context, lambda: topic_fn(research))
        context.data["topic"] = topic
        script_topic = dict(topic)
        script_topic["_quality_improvement_directives"] = [
            item["instruction"] for item in context.data.get("improvement_directives", [])
            if isinstance(item, dict) and "hindi_scriptwriter" in item.get("agents", [])
        ]
        script = self.health.run(
            self.script, context,
            lambda: self.script.generate(script_topic, script_fn, context.mode),
        )
        if seo_fn:
            script = self.health.run(self.seo, context, lambda: seo_fn(script))
        else:
            self.health.run(self.seo, context, lambda: self._validate_seo(script))
        self._validate_seo(script)
        script = self.script.validate_script(script)
        context.data["script"] = script

        async def render_and_validate():
            rendered_output = render_fn(script)
            if inspect.isawaitable(rendered_output):
                rendered_output = await rendered_output
            return self.editor.validate_render_output(rendered_output)

        rendered = await self.health.arun(
            self.editor, context, render_and_validate, retry_safe=False
        )
        context.data["rendered"] = rendered
        quality = self.health.run(
            self.qc, context,
            lambda: self.qc.validate_report(qc_fn(rendered)),
        )
        context.data["qc"] = quality
        return context.data