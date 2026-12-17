"""Verify at least one enabled FreeLLM provider is reachable before video work."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from freellm_fallback import freellm_json


def verify_live_provider() -> dict:
    result = freellm_json(
        'Return ONLY this JSON object, with no markdown: {"health":"ok"}'
    )
    if not isinstance(result, dict) or result.get("health") != "ok":
        raise RuntimeError("FreeLLM live check did not return the expected health JSON.")
    print("FreeLLM live provider connectivity: PASS")
    return result


if __name__ == "__main__":
    verify_live_provider()
