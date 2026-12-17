# Multi-agent YouTube production architecture

The production entry point is `bot.py`; role boundaries and the shared job context live in `agents.py`.

## Current execution path

1. Competitor Research Agent — reads configured public YouTube channel RSS feeds; if no channel IDs are supplied but `YOUTUBE_DATA_API_KEY` is configured, it first discovers relevant public Hindi-finance channels. It enriches those public videos with view, like and comment counts and a recent-upload average per channel.
2. Topic Strategy Agent — asks Gemini to select an original topic using the available public competitor signals; falls back to the safe evergreen topic seed path if model output fails.
3. Hindi Scriptwriter Agent — generates the Hindi narration, scene plan and first-pass title/description/tags.
4. SEO Agent — validates required title, description and tags before rendering.
5. Scene Visual Agent — generates scene artwork through the optional image endpoint, with an explicitly reported designed-card fallback.
6. Voice/Sound Agent — creates Hindi narration with Edge TTS, Google Translate TTS fallback, and offline eSpeak Hindi as the final outage fallback. Per-run circuit breakers stop repeatedly calling a provider after it fails.
7. Video Editor Agent — renders H.264/AAC video at 30 fps: Shorts 1080x1920, long-form 1920x1080. Finance scripts target 14 short scenes or 48 long-form scenes, adapting the uploaded stick-story guide's hook, fast scene changes, expressive stick-figure staging and finance props.
8. Thumbnail Agent — creates a 1280x720 thumbnail from the first scene and title.
9. Quality Control Agent — checks the output with ffprobe and decodes it with FFmpeg.
10. Telegram Approval Agent — sends a preview and waits for the authorized approver's APPROVE/REJECT callback.
11. Analytics Agent — after a successful upload, collects public view/like/comment counters if the optional YouTube Data API key is configured. A separate daily workflow analyzes the latest 50 channel uploads, generates format/topic experiments, and persists successful public-metrics history for the next topic-planning run.

Every completed or failed stage is recorded in `data/last_job.json` with timing and error details.


## Agent supervision and recovery

- `AgentHealthRepairAgent` supervises synchronous and asynchronous orchestrator handoffs.
- A failed idempotent handoff is retried once (bounded; maximum two retries can be configured).
- Existing provider-specific fallbacks remain authoritative; a generic fallback is used only when explicitly supplied.
- Scene artwork and voice handoffs each receive one bounded retry and record repair attempts.
- Thumbnail generation and analytics collection are supervised; Telegram delivery/polling is not blindly retried because an ambiguous network response can duplicate messages or alter approval timing.
- At the end of a completed job, an independent health audit checks that all required specialist roles left execution records. Analytics is required only after a real public upload.
- The audit is stored in the job record as `agent_health`, with missing/failed/recovered agents listed separately.
- The supervisor does not patch its own source code or fabricate missing outputs. A persistent code defect requires a reviewed code change and passing tests; core video generation/QC failures stop the job safely rather than sending a broken preview.

## Configuration

- `COMPETITOR_CHANNEL_IDS`: optional comma-separated public YouTube channel IDs to monitor; defaults to Labour Law Advisor, Finance With Sharan, CA Rahul Malodia and Hindi Financial Education.
- `YOUTUBE_DATA_API_KEY`: optional YouTube Data API key. This API has a free quota; the key is not the Gemini key.
- `YOUTUBE_CHANNEL_ID`: repository variable required by the daily analytics workflow.
- `ENABLE_STICKMAN_ANIMATION`: defaults to `true`; set to `false` to disable the animated stickman overlay.
- `EDGE_TTS_VOICE`: defaults to `hi-IN-MadhurNeural`; offline fallback requires `espeak-ng` and FFmpeg, both installed by the Actions workflows.
- `APPROVAL_TIMEOUT_SECONDS`: currently 10800 seconds (3 hours) in the scheduled workflow; approval is tied to the current Actions run.
- `IMAGE_GEN_URL` / `IMAGE_GEN_API_KEY`: optional image-generation endpoint. Without it, the renderer creates local scene-specific vector illustrations; these are not AI-generated raster images.

## Explicit limitations / safety

- YouTube private CTR, impressions, watch-time and retention are not collected by this implementation. Those require YouTube Analytics OAuth scopes and a separate post-publish reporting workflow.
- Public competitor metrics are directional only; recent uploads are a small sample, not a complete channel benchmark.
- Without configured competitor channel IDs or a YouTube Data API key, competitor research is RSS-only or empty and must be shown as such.
- Upload remains disabled in the workflow (`ENABLE_YOUTUBE_UPLOAD=false`). Telegram approval does not override this safety switch.
- This is a modular role-based orchestration pipeline, not a distributed multi-process agent swarm. Stages currently run in one GitHub Actions job and share one job context.
- The uploaded stick-story kit is a visual/storytelling guide, not a bundled animation engine or media asset pack. The current renderer uses a simple animated stickman overlay and designed vector scenes; it does not reproduce the reference's 3D quality, full multi-character acting or word-level caption timing.
- The image endpoint remains optional. Free, dependable AI image generation is not verified in this repository yet.
- CI smoke tests verify short and long format rendering with generated test audio; a full 5–8 minute live Gemini/voice render and real Telegram delivery still require a successful scheduled/manual production run.
