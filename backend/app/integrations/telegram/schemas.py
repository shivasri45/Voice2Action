"""Pydantic schemas for Telegram Bot API tools."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TelegramSendMessageInput(BaseModel):
    """Input schema for telegram.send_message."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=4096)
    chat_id: str | None = Field(default=None, min_length=1, max_length=64)


class TelegramSendMessageOutput(BaseModel):
    """Normalized output schema for telegram.send_message."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["sent"]
    message_id: int
    sent_at: str
    sent: bool = True
