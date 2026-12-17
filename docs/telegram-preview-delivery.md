# Telegram QA preview delivery

The CI visual-QA workflow sends its generated MP4 sample to the configured Telegram chat when both `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` repository Actions secrets are available. This is preview-only: it does not publish to YouTube. A successful workflow step must be checked for the explicit Telegram API acceptance message; a skipped step is not proof of delivery.
