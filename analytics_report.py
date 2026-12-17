"""Daily public-metrics report for the channel's latest YouTube uploads.

Requires YOUTUBE_DATA_API_KEY and YOUTUBE_CHANNEL_ID. Optional GEMINI_API_KEY
adds a short topic/format optimization summary. Private Studio analytics are
not exposed by the YouTube Data API.
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output" / "analytics_report.json"
HISTORY = ROOT / "data" / "analytics_history.json"


def api_get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "HindiFinanceAnalytics/1.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def duration_seconds(value):
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not match:
        return 0
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def collect(channel_id, api_key):
    query = urllib.parse.urlencode({
        "part": "contentDetails,snippet", "id": channel_id, "key": api_key,
    })
    channel_data = api_get("https://www.googleapis.com/youtube/v3/channels?" + query)
    channels = channel_data.get("items", [])
    if not channels:
        raise RuntimeError("YouTube channel ID was not found or is not accessible.")
    uploads_id = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]

    query = urllib.parse.urlencode({
        "part": "contentDetails", "playlistId": uploads_id,
        "maxResults": 50, "key": api_key,
    })
    playlist = api_get("https://www.googleapis.com/youtube/v3/playlistItems?" + query)
    ids = [item["contentDetails"]["videoId"] for item in playlist.get("items", [])
           if item.get("contentDetails", {}).get("videoId")]
    videos = []
    for offset in range(0, len(ids), 50):
        query = urllib.parse.urlencode({
            "part": "snippet,statistics,contentDetails",
            "id": ",".join(ids[offset:offset + 50]), "key": api_key,
        })
        payload = api_get("https://www.googleapis.com/youtube/v3/videos?" + query)
        for item in payload.get("items", []):
            snippet, stats = item.get("snippet", {}), item.get("statistics", {})
            published = datetime.fromisoformat(snippet["publishedAt"].replace("Z", "+00:00"))
            age_days = max(1 / 24, (datetime.now(timezone.utc) - published).total_seconds() / 86400)
            views = int(stats.get("viewCount", 0))
            likes = int(stats.get("likeCount", 0))
            comments = int(stats.get("commentCount", 0))
            duration = duration_seconds(item.get("contentDetails", {}).get("duration"))
            videos.append({
                "video_id": item["id"], "title": snippet.get("title", ""),
                "published_at": snippet.get("publishedAt", ""),
                "duration_seconds": duration,
                "format": "short" if duration <= 180 else "long",
                "views": views, "likes": likes, "comments": comments,
                "views_per_day": round(views / age_days, 2),
                "engagement_per_view": round((likes + comments) / views, 5) if views else 0,
            })

    for mode in ("short", "long"):
        group = [v["views_per_day"] for v in videos if v["format"] == mode]
        median = sorted(group)[len(group) // 2] if group else 0
        for video in videos:
            if video["format"] == mode:
                video["views_per_day_vs_format_median"] = (
                    round(video["views_per_day"] / median, 2) if median else None
                )

    return {
        "channel_id": channel_id,
        "sample_size": len(videos),
        "videos": sorted(videos, key=lambda v: v["views_per_day"], reverse=True),
        "limitations": [
            "Only public view, like, comment, title and duration data are collected.",
            "Private CTR, impressions, watch time, retention and traffic sources require YouTube Analytics OAuth access.",
            "Views-per-day and format medians are directional comparisons, not causal performance claims.",
        ],
    }


def generate_recommendations(report, api_key):
    from freellm_fallback import freellm_json, is_configured

    if not report.get("videos") or (not api_key and not is_configured()):
        return {"status": "skipped", "reason": "No video data or LLM provider configured"}
    top = report["videos"][:15]
    prompt = (
        "Analyze these public metrics from a Hindi finance YouTube channel. "
        "Suggest 5 original topic directions and 3 format/hook experiments. "
        "Do not copy titles or claim access to CTR/retention. Return JSON only "
        "with keys topic_directions, experiments, caveats. Data: "
        + json.dumps(top, ensure_ascii=False)
    )
    if api_key:
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               + urllib.parse.quote(os.getenv("GEMINI_MODEL", "gemini-3.8-flash"))
               + ":generateContent?key=" + urllib.parse.quote(api_key))
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                           "generationConfig": {"responseMimeType": "application/json"}}).encode()
        request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = json.loads(response.read().decode("utf-8"))
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            text = text.strip().replace("```json", "").replace("```", "").strip()
            return {"status": "generated", "provider": "gemini", "insights": json.loads(text)}
        except Exception as exc:
            if not is_configured():
                raise
            print("Analytics Gemini unavailable; switching to FreeLLM:", type(exc).__name__)
    insights = freellm_json(prompt)
    return {"status": "generated", "provider": "freellm", "insights": insights}


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    api_key = os.getenv("YOUTUBE_DATA_API_KEY", "").strip()
    channel_id = os.getenv("YOUTUBE_CHANNEL_ID", "").strip()
    if not api_key or not channel_id:
        report = {
            "status": "skipped",
            "reason": "Configure YOUTUBE_DATA_API_KEY secret and YOUTUBE_CHANNEL_ID repository variable.",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        }
    else:
        try:
            report = collect(channel_id, api_key)
            report["status"] = "completed"
            report["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
            try:
                report["optimization"] = generate_recommendations(
                    report, os.getenv("GEMINI_API_KEY", "").strip()
                )
            except Exception as exc:
                report["optimization"] = {"status": "failed", "error": str(exc)[:300]}
        except Exception as exc:
            report = {
                "status": "failed", "error": str(exc)[:500],
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if report.get("status") == "completed":
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        HISTORY.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "sample_size": report.get("sample_size", 0),
                      "report": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
