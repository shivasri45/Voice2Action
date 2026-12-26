"""API request and response schemas for AI endpoints."""

from pydantic import BaseModel, ConfigDict, Field


class TranscribeResponse(BaseModel):
    """Normalized response for POST /api/v1/ai/transcribe."""

    model_config = ConfigDict(extra="forbid")

    transcript: str
    language_code: str | None = None
    model: str
    request_id: str | None = None


class UnderstandCommandRequest(BaseModel):
    """Request payload for POST /api/v1/ai/understand."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=4000)


class SynthesizeSpeechRequest(BaseModel):
    """Request payload for POST /api/v1/ai/synthesize."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=2500)
    language_code: str = Field(default="hi-IN", min_length=2, max_length=16)
