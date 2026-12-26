# Voice2Action — Tool Security & Permissions

## Permission Model

- Required permissions (`github.repositories.read`, `github.issues.read`, `telegram.messages.send`, `ai.summarize`, `utility.datetime.read`, `utility.report.generate`) are bound to trusted `ToolDefinition`s in Python.
- `ToolExecutionContext` is constructed exclusively by backend code; LLM-generated permissions and frontend approval claims are never trusted.

## Protections

- **No SSRF / Arbitrary URLs**: GitHub (`https://api.github.com`) and Telegram (`https://api.telegram.org`) clients use fixed base URLs and regex-validated owner/repository identifiers.
- **Recipient Restriction**: `telegram.send_message` only sends to `TELEGRAM_ALLOWED_CHAT_ID`.
- **Single-Use Payload-Bound Confirmations**: `ConfirmationManager` issues short-lived tokens bound to `(tool_id, destination, canonical_params_hash)` and consumes them on first use.
- **Prompt Injection Defense**: `ai.summarize` isolates untrusted input in the `user` message and has no access to the tool registry or credentials.
- **No Filesystem Writes**: `utility.create_text_report` returns structured markdown in memory without writing to disk.
- **Prototype Limitation**: Multi-user credential storage, OAuth, RBAC, and secret rotation are future production requirements.
