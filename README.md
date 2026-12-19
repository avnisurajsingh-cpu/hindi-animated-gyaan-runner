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
7. The active niche is Hindi Science, Psychology & Everyday Mysteries; do not revert to Finance without explicit approval.
6. Do not reintroduce 3D, gorilla/monkey characters, puppet rigs, character-rig animation, or audio-driven lip-sync.

## Output target
- 2 Shorts per day: 1080x1920, 30 FPS.
- 2 long videos per day: 1920x1080, 30 FPS.
- Hindi science, psychology and everyday-mystery storytelling with scene-specific 2D stickman visuals, narration, audio, thumbnails, metadata, and QA.

## Security
All credentials must be supplied through repository Actions secrets. Never commit secret values or a populated local .env file.

Visual QA now includes a regression test for six distinct consecutive science-scene compositions and phrase-sized Hindi captions. Each runner push validates the latest `main` snapshot from the private source repository.
