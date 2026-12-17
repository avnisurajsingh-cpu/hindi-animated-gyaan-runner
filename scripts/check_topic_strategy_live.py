"""Verify the real FreeLLM pool can produce a unique Hindi-finance topic."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents import TopicStrategyAgent
from freellm_fallback import freellm_json


COMPETITOR_TITLE = "UPI fraud se kaise bache: paanch zaroori safety rules"
RECENT_TOPIC = "Credit card ka minimum due bharne ka nuksan"


def verify_live_topic() -> dict:
    research = {
        "source": "live_freellm_topic_check",
        "videos": [{
            "title": COMPETITOR_TITLE,
            "format": "short",
            "duration_seconds": 45,
            "views": 1200,
        }],
        "topic_history": [{"topic": RECENT_TOPIC}],
    }
    result = TopicStrategyAgent().select(
        research=research,
        fallback=lambda: {"topic": "घर के रोज़मर्रा खर्च का बजट बनाने के तरीके"},
        generate_json=freellm_json,
        mode="short",
    )
    topic = str(result.get("topic", "")).strip()
    if result.get("duplicate_check") != "passed":
        raise RuntimeError("Live LLM did not produce a model-generated topic that passed duplicate checks.")
    if len(topic) < 8 or TopicStrategyAgent._is_duplicate(
        topic, [COMPETITOR_TITLE, RECENT_TOPIC]
    ):
        raise RuntimeError("Live topic is empty or duplicates recent/competitor topics.")
    print("Live FreeLLM topic strategy: PASS")
    print("Live topic length:", len(topic))
    return result


if __name__ == "__main__":
    verify_live_topic()
