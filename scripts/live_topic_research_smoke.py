"""Live, no-API-key smoke test for the default public Hindi-finance RSS sources."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents import CompetitorResearchAgent

# Force the free public RSS path: no API key and no caller-supplied channel list.
os.environ.pop("YOUTUBE_DATA_API_KEY", None)
os.environ.pop("COMPETITOR_CHANNEL_IDS", None)

result = CompetitorResearchAgent().research()
videos = result.get("videos", [])
channels = sorted({item.get("channel_id", "") for item in videos if item.get("channel_id")})
summary = {
    "source": result.get("source"),
    "configured_channels": result.get("configured_channels"),
    "channels_with_recent_uploads": len(channels),
    "public_videos_found": len(videos),
    "sample_titles": [item.get("title", "") for item in videos[:8]],
    "feed_failures": result.get("failures", []),
    "limitations": result.get("limitations", []),
}
print(json.dumps(summary, ensure_ascii=False, indent=2))
if result.get("source") != "rss_titles_dates_only":
    raise SystemExit("Expected the free RSS-only research path.")
if not videos or not channels:
    raise SystemExit("Live public competitor RSS check returned no usable video entries.")
if not all(item.get("title") and item.get("video_id") and item.get("published") for item in videos):
    raise SystemExit("At least one live RSS entry is missing a title, video ID, or publication date.")
print("LIVE_PUBLIC_TOPIC_RESEARCH=PASS")
