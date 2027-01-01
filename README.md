# HINDI ANIMATED GYAAN V2 — Execution Repository

This public repository is the execution copy for the HINDI ANIMATED GYAAN V2 project.

## Source of truth
- Original private repository: https://github.com/avnisurajsingh-cpu/yt-finance-automation
- The private repository remains the protected source/backup.
- This repository will receive only a security-reviewed snapshot. Never copy API keys, Telegram tokens, OAuth credentials, YouTube credentials, private certificates, or secret-bearing local configuration.

## Non-negotiable production gates
1. Complete Stage 1 implementation, integration, tests, and production verification before Stage 2.
2. Never fabricate generated media or mark an unverified stage complete.
3. YouTube public uploads remain disabled unless explicitly authorized.
4. Telegram approval is mandatory before any upload.
5. No paid services or subscriptions; use free/open-source components only.
6. The active niche is Hindi Gyaan, psychology, business, and educational animation; do not restrict research to finance.
7. Use scene-led 2D illustrated environments and object motion. Do not reintroduce Bunty/Gorilla/monkey characters, moving character puppets, rigs, or lip-sync.

## Output target
- 2 Shorts per day only: 1080x1920, 30 FPS. Long-video production is paused.
- Hindi Gyaan, psychology, business, and educational storytelling with scene-specific 2D illustrated visuals, Hindi narration, audio, thumbnails, metadata, and QA.

## Security
All credentials must be supplied through repository Actions secrets. Never commit secret values or a populated local .env file.

Visual QA now includes a regression test for six distinct consecutive finance-scene compositions and phrase-sized Hindi captions. Each runner push validates the latest `main` snapshot from the private source repository. The private source now validates the requested script schema at the provider level so malformed JSON payloads fail over to the next live FreeLLM provider.


## Verified CPU 2D motion path
The private source renderer now includes a deterministic per-scene 2D subject-motion layer for CPU-only runners. Production acceptance is conditional on frame-to-frame motion verification; camera-only pan/zoom is not accepted. The optional CogVideoX GPU backend remains an enhancement, not a production prerequisite.

Production QA evidence is retained only after explicit Telegram approval.

## Optional GPU video enhancement
CogVideoX image-to-video is integrated as an opt-in per-scene enhancement. It remains disabled by default and requires a compatible CUDA GPU, sufficient VRAM, model dependencies, and model-license review. If unavailable or a scene generation fails, the renderer falls back to the narration-synchronized illustrated-motion path. CI verifies the integration contract and fallback, not real GPU inference.
