# Security and migration audit

Date: 2026-12-17
Source repository: avnisurajsingh-cpu/yt-finance-automation
Source snapshot reviewed: stage1/agent-supervisor-integration (b31d80e3b81917342aafb5541bab2ac1a7fd5ef4)
Destination: avnisurajsingh-cpu/hindi-animated-gyaan-runner

## Findings

- Current text files in the reviewed source snapshot were scanned for common GitHub token, Google API key, OpenAI-style key, private-key-block, and obvious inline key/token/password assignments. No matching credential strings were found in the files inspected.
- This is a pattern scan, not a guarantee that every possible secret format is absent.
- Source documentation explicitly warns that the supplied FreeLLM archive contains credential-bearing configuration and local session/server credential files. That archive and its credential-bearing contents are excluded from this public migration. Rotate credentials from that archive before production use.
- Source documentation describes 18 provider entries, 9 enabled. This does not establish that the user's requested 16 API keys are configured or live. Do not claim all 16 are integrated until the provider map is configured privately and each provider has been checked.
- Runtime history (data/topic_history.json), local output, logs, audio/video artifacts, and local credentials are excluded from the public snapshot.
- Source Git history will not be copied. The destination will be assembled as a reviewed source snapshot, avoiding accidental publication of old historical blobs.
- Original repository remains private and unchanged.

## Branch reconciliation required before application code migration

- stage1/agent-supervisor-integration is 34 commits ahead of main and contains the supervisor/agent handoff work.
- stage1/animated-scene-compositing is 11 commits ahead and 5 behind main; it contains later visual-compositing changes to bot.py, illustrated_scene.py, and stickman_engine.py.
- stage1/audio-production is 42 commits ahead and 5 behind main, is reported non-mergeable, and contains audio_pipeline.py plus bundled audio assets.
- These branches cannot safely be flattened by copying one branch alone. Shared files must be reconciled and then tested together before migration.

## Runner verification

The destination's public GitHub Actions runner check completed successfully:
- Run: 49991205163
- Job: 154095023255
- Runner: GitHub Actions 1000000592 (ubuntu-latest)
- Conclusion: success

This verifies runner allocation only. It does not verify application tests, live provider calls, rendering, Telegram approval, or YouTube integration.
