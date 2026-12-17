"""Validate Freesound API token without exposing it in logs."""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def check_api_key(api_key: str) -> dict:
    params = urllib.parse.urlencode({
        "query": "notification",
        "page_size": 1,
        "fields": "id,name,license,previews,url",
    })
    request = urllib.request.Request(
        f"https://freesound.org/apiv2/search/?{params}",
        headers={
            "Authorization": f"Token {api_key}",
            "Accept": "application/json",
            "User-Agent": "HindiAnimatedGyaanV2/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            if response.status != 200:
                raise RuntimeError(f"Freesound returned HTTP {response.status}")
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Never print request headers or the API token.
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8"))
            detail = str(body.get("detail", ""))[:240]
        except Exception:
            pass
        raise RuntimeError(
            f"Freesound authentication/request failed: HTTP {exc.code}"
            + (f" ({detail})" if detail else "")
        ) from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Freesound network request failed: {exc.reason}") from None

    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise RuntimeError("Freesound API returned an unexpected search response.")
    results = payload["results"]
    if not results:
        raise RuntimeError("Freesound API authenticated, but the test query returned no sounds.")
    first = results[0]
    if not isinstance(first, dict) or not first.get("id") or not first.get("license"):
        raise RuntimeError("Freesound search response is missing sound/license metadata.")
    return {
        "result_count": len(results),
        "sample_sound_id": first.get("id"),
        "sample_license": first.get("license"),
        "preview_available": bool((first.get("previews") or {}).get("preview-hq-mp3")
                                  or (first.get("previews") or {}).get("preview-lq-mp3")),
    }


def main() -> int:
    api_key = os.getenv("FREESOUND_API_KEY", "").strip()
    if not api_key:
        print("::error::FREESOUND_API_KEY GitHub Actions secret is missing.")
        return 1
    try:
        result = check_api_key(api_key)
    except Exception as exc:
        print(f"::error::{exc}")
        return 1
    print("Freesound API authentication: PASS")
    print(f"Search endpoint: PASS | results={result['result_count']}")
    print(f"Sample sound metadata: PASS | id={result['sample_sound_id']}")
    print(f"License metadata present: PASS | {result['sample_license']}")
    print(f"Preview URL present: {'YES' if result['preview_available'] else 'NO'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
