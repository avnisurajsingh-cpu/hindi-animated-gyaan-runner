# Telegram QA preview delivery

Telegram preview delivery is a required CI gate. The workflow renders and validates the MP4 first, then sends it to Telegram. If either credential is missing or the Telegram API rejects the upload, the workflow fails instead of showing a misleading green result.

## One-time GitHub setup

1. Open the repository: https://github.com/avnisurajsingh-cpu/hindi-animated-gyaan-runner
2. Go to **Settings → Secrets and variables → Actions**.
3. Under **Repository secrets**, choose **New repository secret**.
4. Add `TELEGRAM_BOT_TOKEN` with the token from the Telegram bot created through **@BotFather**.
5. Add `TELEGRAM_CHAT_ID` with the destination chat ID. The bot must already be a member of that chat; for a private group, add it to the group first.
6. Do not put either value in source code, workflow YAML, commits, issues, or chat messages.

After both secrets are saved, open **Actions → Python and video-render smoke tests → Run workflow** (or push a commit). The job's final Telegram step must say **Telegram sample delivery: API accepted the video**. A successful workflow alone is not enough unless that exact step is green.

This sends only a QA preview to Telegram. It does not publish to YouTube; public YouTube upload remains OFF.
