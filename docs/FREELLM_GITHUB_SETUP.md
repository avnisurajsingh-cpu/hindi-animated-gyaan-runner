# FreeLLM on GitHub Actions

This repository uses the FreeLLM provider-pool format from the supplied setup, adapted to Python so GitHub-hosted runners do not depend on an Android-only `127.0.0.1` service.

## Required repository secret

Create one GitHub Actions repository secret named:

`FREELLM_PROVIDERS_JSON`

Its value must be JSON in the same structure as the supplied FreeLLM `keys.json` file:

```json
{
  "byPlatform": {
    "provider_id": {
      "enabled": true,
      "baseURL": "https://provider.example/v1",
      "apiKey": "REPLACE_WITH_PROVIDER_KEY",
      "preferredModels": ["provider-model-id"]
    }
  }
}
```

- Keep the provider's actual key only in the GitHub secret; never commit it in this repository.
- Each `baseURL` must be the provider's OpenAI-compatible API base URL, not the full `/chat/completions` URL.
- Use the exact model IDs accepted by that provider.
- Set `enabled` to `false` for providers that should not be used.
- Multiple model IDs can be supplied in `preferredModels`; they are tried in order.
- The JSON may contain a `byPlatform` object with any number of provider entries.

## Runtime behavior

1. Gemini remains the primary provider when `GEMINI_API_KEY` is present.
2. Gemini HTTP 429 immediately switches to the FreeLLM pool rather than waiting through the full Gemini retry loop.
3. Other Gemini failures also switch to FreeLLM after the configured Gemini retry behavior.
4. FreeLLM providers are tried in configuration order. HTTP 429 puts that provider/model on a bounded in-process cooldown and the next model/provider is tried.
5. API keys, request bodies, response bodies and full provider URLs are not written to application logs.
6. If no provider succeeds, the existing safe topic/script fallback behavior remains in effect.

## Important: credentials in the supplied archive

The archive contains credential-bearing configuration and local session/server credential files. Do not upload the archive contents to GitHub. Rotate the API keys and local server credentials contained in that archive before production use.

## Current integration boundary

The supplied ZIP's `keys.json` has 18 provider entries, of which 9 are marked enabled. Preserve that provider map in the `FREELLM_PROVIDERS_JSON` secret; do not commit its credential values or upload the archive's local session/server credential files. Live provider verification cannot be marked complete until the repository secret is configured and a real GitHub Actions run succeeds using it.
