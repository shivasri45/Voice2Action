# Voice2Action — Authoritative Tool Catalog

All tools are registered in `backend/app/tools/builtin.py` and shared between the compiler and runtime `ToolRegistry`.

| Tool ID | Integration | Side Effect | Required Config | Required Permissions |
| :--- | :--- | :--- | :--- | :--- |
| `github.list_open_issues` | `github` | `read_only` | `GITHUB_TOKEN` | `github.issues.read` |
| `github.list_repositories` | `github` | `read_only` | `GITHUB_TOKEN` | `github.repositories.read` |
| `telegram.send_message` | `telegram` | `external_write` | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_CHAT_ID` | `telegram.messages.send` |
| `ai.summarize` | `sarvam` | `ai_generation` | `SARVAM_API_KEY` | `ai.summarize` |
| `utility.current_datetime` | `utility` | `read_only` | None | `utility.datetime.read` |
| `utility.create_text_report` | `utility` | `internal_generation` | None | `utility.report.generate` |
