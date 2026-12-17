"""Fail-fast validation for LLM secrets before expensive video generation."""
from __future__ import annotations
import json
import os
import sys
from urllib.parse import urlparse


def validate_llm_config(gemini_key: str, freellm_raw: str) -> tuple[bool, int, int]:
    """Return (ok, configured-provider-count, enabled-provider-count)."""
    if not freellm_raw.strip():
        return False, 0, 0
    try:
        config = json.loads(freellm_raw)
    except json.JSONDecodeError as exc:
        raise ValueError("FREELLM_PROVIDERS_JSON is not valid JSON") from exc
    if not isinstance(config, dict):
        raise ValueError("FreeLLM configuration must be a JSON object")
    providers = config.get("byPlatform", config)
    if not isinstance(providers, dict):
        raise ValueError("FreeLLM byPlatform must be a JSON object")
    configured = enabled = 0
    for name, provider in providers.items():
        if not isinstance(provider, dict):
            continue
        key = next((provider.get(k, "").strip() for k in ("apiKey", "api_key", "key")
                    if isinstance(provider.get(k), str) and provider.get(k).strip()), "")
        base = next((provider.get(k, "").strip() for k in ("baseURL", "baseUrl", "url")
                     if isinstance(provider.get(k), str) and provider.get(k).strip()), "")
        models = provider.get("preferredModels", provider.get("models", provider.get("model", [])))
        if isinstance(models, str):
            models = [models]
        valid_models = [m for m in models if isinstance(m, str) and m.strip()] if isinstance(models, list) else []
        if key and base and valid_models:
            configured += 1
            parsed = urlparse(base)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError(f"FreeLLM provider '{name}' has an invalid baseURL")
            if provider.get("enabled", True) is not False:
                enabled += 1
    # The fallback pool is a production requirement for this project;
    # Gemini alone must not silently pass preflight.
    return enabled > 0, configured, enabled


def main() -> int:
    gemini = os.getenv("GEMINI_API_KEY", "").strip()
    raw = os.getenv("FREELLM_PROVIDERS_JSON", "")
    try:
        ok, configured, enabled = validate_llm_config(gemini, raw)
    except ValueError as exc:
        print(f"LLM CONFIG ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"LLM preflight: Gemini configured={'yes' if gemini else 'no'}; "
          f"FreeLLM providers configured={configured}; enabled={enabled}")
    if not ok:
        print("LLM CONFIG ERROR: FREELLM_PROVIDERS_JSON is required and must contain "
              "at least one enabled provider with a valid key, baseURL, and model.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
