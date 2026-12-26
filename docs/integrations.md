# Voice2Action — External Integrations Setup & Behavior

## Environment Configuration (`backend/.env`)

```env
GITHUB_TOKEN=
GITHUB_DEFAULT_OWNER=
GITHUB_DEFAULT_REPOSITORY=

TELEGRAM_BOT_TOKEN=
TELEGRAM_ALLOWED_CHAT_ID=

INTEGRATION_TIMEOUT_SECONDS=20
INTEGRATION_MAX_RETRIES=2
MAX_TOOL_OUTPUT_BYTES=262144
ENABLE_LOCAL_TOOL_TESTING=false
```

- **GitHub**: Create a fine-grained personal access token with read-only `Issues` and `Metadata` permissions. `github.list_open_issues` excludes pull requests (`"pull_request" in item`) and sets `truncated=true` when results are capped.
- **Telegram**: Create a bot via `@BotFather`, get your numeric `TELEGRAM_ALLOWED_CHAT_ID`, and send `/start` to the bot first. Connection verification (`POST /api/v1/integrations/telegram/test`) calls `getMe` and `getChat` without sending messages.
- **Ambiguous Delivery**: `telegram.send_message` never auto-retries after a timeout or network error; it returns `status="indeterminate"` because exactly-once external delivery cannot be guaranteed without provider-supported idempotency.
- **Local Tool Testing**: Set `ENABLE_LOCAL_TOOL_TESTING=true` in local development to enable `POST /api/v1/tools/{tool_id}/confirm` and `POST /api/v1/tools/{tool_id}/test`.

## Live Smoke Test

```powershell
cd backend
$env:PYTHONPATH="."
.\.venv\Scripts\python.exe evals/live_tools_smoke.py
# Optional (only when you explicitly want to send a real Telegram test message):
.\.venv\Scripts\python.exe evals/live_tools_smoke.py --allow-send-test-message
```
