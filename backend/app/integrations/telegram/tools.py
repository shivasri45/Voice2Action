"""Telegram tool definition and handler for the central ToolRegistry."""

from pydantic import BaseModel

from app.core.config import Settings
from app.integrations.telegram.client import TelegramClient, TelegramClientError
from app.integrations.telegram.schemas import (
    TelegramSendMessageInput,
    TelegramSendMessageOutput,
)
from app.tools.context import ToolExecutionContext
from app.tools.definitions import ToolDefinition
from app.tools.registry import HandlerExecutionOutcome, ToolRegistry
from app.tools.schemas import ToolRetryPolicy, ToolSideEffect


def register_telegram_tools(
    registry: ToolRegistry,
    telegram_client: TelegramClient,
    settings: Settings,
) -> None:
    """Register Telegram notification tool with strict destination enforcement."""

    async def handle_send_message(
        params: BaseModel, ctx: ToolExecutionContext
    ) -> HandlerExecutionOutcome:
        assert isinstance(params, TelegramSendMessageInput)
        allowed_chat = (
            ctx.approved_destinations.get("telegram") or settings.telegram_allowed_chat_id
        )
        if not allowed_chat:
            return HandlerExecutionOutcome(
                status="failed",
                error_code="telegram_not_configured",
                error_message="No approved Telegram chat destination is configured.",
            )

        target_chat = params.chat_id or allowed_chat
        if target_chat != allowed_chat:
            return HandlerExecutionOutcome(
                status="failed",
                error_code="unapproved_destination",
                error_message=(
                    "Requested chat_id does not match the approved Telegram destination."
                ),
            )

        try:
            output = await telegram_client.send_message(
                chat_id=target_chat,
                text=params.message,
            )
            return HandlerExecutionOutcome(
                status="succeeded",
                output=output.model_dump(mode="json"),
                attempt=1,
            )
        except TelegramClientError as exc:
            return HandlerExecutionOutcome(
                status="indeterminate" if exc.uncertain else "failed",
                error_code=exc.code,
                error_message=exc.message,
            )

    registry.register(
        ToolDefinition(
            id="telegram.send_message",
            description="Send a plain-text notification message to the approved Telegram chat.",
            integration="telegram",
            input_model=TelegramSendMessageInput,
            output_model=TelegramSendMessageOutput,
            input_schema={
                "type": "object",
                "properties": {
                    "chat_id": {"type": "string", "minLength": 1},
                    "message": {"type": "string", "minLength": 1, "maxLength": 4096},
                },
                "required": ["message"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "status": {"type": "string"},
                    "message_id": {"type": "integer"},
                    "sent_at": {"type": "string"},
                    "sent": {"type": "boolean"},
                },
                "required": ["status", "message_id", "sent_at", "sent"],
            },
            required_permissions=["telegram.messages.send"],
            side_effect=ToolSideEffect.EXTERNAL_WRITE,
            required_config=["TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_CHAT_ID"],
            default_timeout_seconds=15,
            timeout_seconds_max=30,
            retry_policy=ToolRetryPolicy(
                max_attempts=1, retry_on_timeout=False, retry_on_5xx=False
            ),
            requires_confirmation=True,
        ),
        handle_send_message,
    )
