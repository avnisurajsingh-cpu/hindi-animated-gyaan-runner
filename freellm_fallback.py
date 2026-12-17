"""OpenAI-compatible provider rotation adapted from the supplied FreeLLM fallback."""
from __future__ import annotations
import json, logging, os, re, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable

log = logging.getLogger("freellm-fallback")
_COOLDOWNS: dict[str, float] = {}

def _providers(raw: str | None = None) -> dict[str, Any]:
    raw = os.getenv("FREELLM_PROVIDERS_JSON", "") if raw is None else raw
    if not raw.strip(): return {}
    try: config = json.loads(raw)
    except json.JSONDecodeError as exc: raise RuntimeError("FREELLM_PROVIDERS_JSON is not valid JSON") from exc
    if not isinstance(config, dict): raise RuntimeError("FreeLLM configuration must be a JSON object")
    result = config.get("byPlatform", config)
    if not isinstance(result, dict): raise RuntimeError("FreeLLM byPlatform must be a JSON object")
    return result

def is_configured() -> bool:
    return bool(os.getenv("FREELLM_PROVIDERS_JSON", "").strip())

def _key(p: dict[str, Any]) -> str:
    return next((p[k].strip() for k in ("apiKey", "api_key", "key") if isinstance(p.get(k), str) and p[k].strip()), "")

def _base(p: dict[str, Any]) -> str:
    return next((p[k].strip().rstrip("/") for k in ("baseURL", "baseUrl", "url") if isinstance(p.get(k), str) and p[k].strip()), "")

def _models(p: dict[str, Any]) -> list[str]:
    values = p.get("preferredModels", p.get("models", p.get("model", [])))
    if isinstance(values, str): values = [values]
    return [v.strip() for v in values if isinstance(v, str) and v.strip()] if isinstance(values, list) else []

def _cooldown_seconds(value: str | None) -> float:
    if not value: return 60.0
    try: return max(1.0, min(300.0, float(value)))
    except (TypeError, ValueError):
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None: date = date.replace(tzinfo=timezone.utc)
            return max(1.0, min(300.0, (date-datetime.now(timezone.utc)).total_seconds()))
        except (TypeError, ValueError, OverflowError): return 60.0

def _parse_completion(payload: dict[str, Any]) -> dict[str, Any]:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices: raise ValueError("empty completion")
    msg = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
    content = msg.get("content", "") if isinstance(msg, dict) else ""
    if isinstance(content, list):
        content = "".join(x.get("text", "") for x in content if isinstance(x, dict) and isinstance(x.get("text"), str))
    if not isinstance(content, str) or not content.strip(): raise ValueError("empty message content")
    content = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content.strip(), flags=re.I)
    try: result = json.loads(content)
    except json.JSONDecodeError:
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start: raise ValueError("response is not JSON")
        result = json.loads(content[start:end+1])
    if not isinstance(result, dict): raise ValueError("JSON response must be an object")
    return result

def freellm_json(prompt: str, *, config: dict[str, Any] | None = None,
                 opener: Callable[..., Any] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    providers = _providers() if config is None else config
    opener = opener or urllib.request.urlopen
    failures, attempted = [], 0
    for name, provider in providers.items():
        if not isinstance(provider, dict) or provider.get("enabled", True) is False: continue
        key, base, models = _key(provider), _base(provider), _models(provider)
        if not key or not base or not models: continue
        parsed = urllib.parse.urlparse(base)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            failures.append(f"{name}:invalid_endpoint"); continue
        for model in models:
            cid = f"{name}:{model}"
            if _COOLDOWNS.get(cid, 0) > clock():
                failures.append(f"{name}/{model}:cooldown"); continue
            attempted += 1
            body = {"model": model, "messages": [{"role": "user", "content": prompt}],
                    "stream": False, "temperature": 0.7}
            req = urllib.request.Request(base + "/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                         "User-Agent": "yt-finance-automation/1.0"}, method="POST")
            try:
                with opener(req, timeout=60) as response: raw = response.read()
                result = _parse_completion(json.loads(raw.decode("utf-8")))
                log.info("FreeLLM provider succeeded: %s / %s", name, model)
                return result
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    _COOLDOWNS[cid] = clock() + _cooldown_seconds(retry_after)
                failures.append(f"{name}/{model}:http_{int(exc.code)}")
            except (urllib.error.URLError, TimeoutError, OSError):
                failures.append(f"{name}/{model}:network_error")
            except (ValueError, TypeError, KeyError, json.JSONDecodeError):
                failures.append(f"{name}/{model}:invalid_response")
            except Exception:
                failures.append(f"{name}/{model}:request_error")
    if attempted == 0: raise RuntimeError("No enabled FreeLLM providers available (configuration missing or providers cooling down).")
    raise RuntimeError("All configured FreeLLM providers failed: " + ", ".join(failures[:40]))

def clear_cooldowns() -> None:
    _COOLDOWNS.clear()
