"""Tests for Telegram Bot API client, confirmation binding, and uncertainty."""

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.telegram.client import TelegramClient
from app.integrations.telegram.tools import register_telegram_tools
from app.tools.context import ToolExecutionContext
from app.tools.exceptions import ToolPermissionDeniedError
from app.tools.registry import ToolRegistry


def _telegram_registry(handler: object) -> tuple[ToolRegistry, Settings, TelegramClient]:
    settings = Settings(
        app_env="test",
        telegram_bot_token=SecretStr("12345:bot-token"),
        telegram_allowed_chat_id="999999",
    )
    client = TelegramClient(settings, transport=httpx.MockTransport(handler))  # type: ignore[arg-type]
    registry = ToolRegistry()
    register_telegram_tools(registry, client, settings)
    return registry, settings, client


@pytest.mark.anyio
async def test_telegram_send_message_confirmed_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/sendMessage")
        return httpx.Response(
            200,
            json={"ok": True, "result": {"message_id": 42, "date": 1700000000}},
        )

    registry, settings, tg = _telegram_registry(handler)
    params = {"message": "Alert: 6 open issues"}
    token, _ = registry.confirmations.issue(
        tool_id="telegram.send_message",
        destination="999999",
        params=params,
    )
    ctx = ToolExecutionContext(
        request_id="req-1",
        authorized_capabilities={"telegram.messages.send"},
        approved_destinations={"telegram": "999999"},
        confirmation_token=token,
    )
    try:
        res = await registry.invoke(
            tool_id="telegram.send_message",
            params=params,
            context=ctx,
            settings=settings,
        )
        assert res.status == "succeeded"
        assert res.output is not None
        assert res.output["message_id"] == 42

        # Reusing the same single-use confirmation token must be rejected
        with pytest.raises(ToolPermissionDeniedError):
            await registry.invoke(
                tool_id="telegram.send_message",
                params=params,
                context=ctx,
                settings=settings,
            )
    finally:
        await tg.aclose()


@pytest.mark.anyio
async def test_telegram_rejects_unapproved_destination() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Telegram API must not be called for unapproved chat")

    registry, settings, tg = _telegram_registry(handler)
    params = {"chat_id": "111111", "message": "Spoofed destination"}
    token, _ = registry.confirmations.issue(
        tool_id="telegram.send_message",
        destination="999999",
        params=params,
    )
    ctx = ToolExecutionContext(
        request_id="req-1",
        authorized_capabilities={"telegram.messages.send"},
        approved_destinations={"telegram": "999999"},
        confirmation_token=token,
    )
    try:
        res = await registry.invoke(
            tool_id="telegram.send_message",
            params=params,
            context=ctx,
            settings=settings,
        )
    finally:
        await tg.aclose()

    assert res.status == "failed"
    assert res.error is not None and res.error.code == "unapproved_destination"


@pytest.mark.anyio
async def test_telegram_timeout_is_indeterminate_with_no_retry() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timeout")

    registry, settings, tg = _telegram_registry(handler)
    params = {"message": "Alert"}
    token, _ = registry.confirmations.issue(
        tool_id="telegram.send_message",
        destination="999999",
        params=params,
    )
    ctx = ToolExecutionContext(
        request_id="req-1",
        authorized_capabilities={"telegram.messages.send"},
        approved_destinations={"telegram": "999999"},
        confirmation_token=token,
    )
    try:
        res = await registry.invoke(
            tool_id="telegram.send_message",
            params=params,
            context=ctx,
            settings=settings,
        )
    finally:
        await tg.aclose()

    assert calls == 1  # Must NEVER auto-retry external write on timeout
    assert res.status == "indeterminate"
    assert res.error is not None and res.error.code == "telegram_delivery_uncertain"
