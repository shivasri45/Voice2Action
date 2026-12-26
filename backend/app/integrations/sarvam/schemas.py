"""Internal schemas for Sarvam AI provider adapters."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatMessage(BaseModel):
    """Single chat message passed to Sarvam LLM."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str = Field(..., min_length=1, max_length=32000)


class SarvamTranscriptResult(BaseModel):
    """Normalized output from Sarvam Saaras speech-to-text."""

    model_config = ConfigDict(extra="forbid")

    transcript: str
    language_code: str | None = None
    model: str
    request_id: str | None = None


class SarvamTextGenerationResult(BaseModel):
    """Normalized output from Sarvam LLM chat completions."""

    model_config = ConfigDict(extra="forbid")

    text: str
    model: str
    request_id: str | None = None
    usage: dict[str, int] | None = None


class CommandUnderstanding(BaseModel):
    """Phase 2 structured intent summary for voice/text commands."""

    model_config = ConfigDict(extra="forbid")

    intent_summary: str = Field(..., min_length=1, max_length=500)
    language: str = Field(..., min_length=2, max_length=32)
    task_description: str = Field(..., min_length=1, max_length=1000)
    requires_clarification: bool
    clarification_question: str | None = Field(default=None, max_length=500)


class SarvamTTSResult(BaseModel):
    """Normalized output from Sarvam Bulbul text-to-speech."""

    model_config = ConfigDict(extra="forbid")

    audio_bytes: bytes
    media_type: str = "audio/wav"
    model: str
    request_id: str | None = None


class SarvamChatCompletionResponse(BaseModel):
    """Minimal validated subset of Sarvam /v2/chat/completions JSON response."""

    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    model: str | None = None
    choices: list[dict[str, Any]] = Field(default_factory=list)
    usage: dict[str, Any] | None = None
