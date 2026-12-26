"""Optional live integration smoke test script.

Usage:
  cd backend
  $env:PYTHONPATH="."
  .\.venv\Scripts\python.exe evals/live_tools_smoke.py
  .\.venv\Scripts\python.exe evals/live_tools_smoke.py --allow-send-test-message
"""

import argparse
import asyncio

from app.core.config import Settings
from app.integrations.github.client import GitHubClient
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.telegram.client import TelegramClient
from app.tools.builtin import build_tool_registry
from app.tools.context import ToolExecutionContext


async def run_smoke(allow_send_test_message: bool) -> int:
    settings = Settings()
    sarvam_http = SarvamHttpClient(settings)
    github_client = GitHubClient(settings)
    telegram_client = TelegramClient(settings)
    registry = build_tool_registry(
        settings=settings,
        sarvam_http_client=sarvam_http,
        github_client=github_client,
        telegram_client=telegram_client,
    )

    try:
        # 1. Utility tools (always available)
        dt_res = await registry.invoke(
            tool_id="utility.current_datetime",
            params={"timezone": "Asia/Kolkata"},
            context=ToolExecutionContext(
                request_id="smoke-dt",
                authorized_capabilities={"utility.datetime.read"},
            ),
            settings=settings,
        )
        print("utility.current_datetime:", dt_res.status)

        # 2. GitHub (if configured)
        if settings.github_token is not None:
            gh_res = await registry.invoke(
                tool_id="github.list_repositories",
                params={"limit": 3},
                context=ToolExecutionContext(
                    request_id="smoke-gh",
                    authorized_capabilities={"github.repositories.read"},
                ),
                settings=settings,
            )
            print("github.list_repositories:", gh_res.status)
        else:
            print("github.list_repositories: SKIPPED (GITHUB_TOKEN not set)")

        # 3. Sarvam summarize (if configured)
        if settings.sarvam_api_key is not None:
            ai_res = await registry.invoke(
                tool_id="ai.summarize",
                params={
                    "text": "Voice2Action compiles voice commands into safe DAG workflows.",
                    "language": "en-IN",
                },
                context=ToolExecutionContext(
                    request_id="smoke-ai",
                    authorized_capabilities={"ai.summarize"},
                ),
                settings=settings,
            )
            print("ai.summarize:", ai_res.status)
        else:
            print("ai.summarize: SKIPPED (SARVAM_API_KEY not set)")

        # 4. Telegram (getMe/getChat by default; send only with --allow-send-test-message)
        if settings.telegram_bot_token is not None and settings.telegram_allowed_chat_id:
            if allow_send_test_message:
                params = {"message": "Voice2Action Phase 4 live smoke test."}
                token, _ = registry.confirmations.issue(
                    tool_id="telegram.send_message",
                    destination=settings.telegram_allowed_chat_id,
                    params=params,
                )
                tg_res = await registry.invoke(
                    tool_id="telegram.send_message",
                    params=params,
                    context=ToolExecutionContext(
                        request_id="smoke-tg",
                        authorized_capabilities={"telegram.messages.send"},
                        approved_destinations={"telegram": settings.telegram_allowed_chat_id},
                        confirmation_token=token,
                    ),
                    settings=settings,
                )
                print("telegram.send_message:", tg_res.status)
            else:
                bot_user = await telegram_client.verify_connection()
                print(f"telegram.verify_connection: OK (bot=@{bot_user})")
        else:
            print("telegram: SKIPPED (TELEGRAM_BOT_TOKEN or TELEGRAM_ALLOWED_CHAT_ID not set)")
    finally:
        await sarvam_http.aclose()
        await github_client.aclose()
        await telegram_client.aclose()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Voice2Action Phase 4 Live Tools Smoke Test")
    parser.add_argument(
        "--allow-send-test-message",
        action="store_true",
        help="Explicitly allow sending a real Telegram test message.",
    )
    args = parser.parse_args()
    return asyncio.run(run_smoke(args.allow_send_test_message))


if __name__ == "__main__":
    raise SystemExit(main())
