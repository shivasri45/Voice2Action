"""Normalized schemas for tool status, side effects, retry policies, and results."""

import uuid
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolSideEffect(StrEnum):
    """Side-effect classification for tools."""

    READ_ONLY = "read_only"
    AI_GENERATION = "ai_generation"
    INTERNAL_GENERATION = "internal_generation"
    EXTERNAL_WRITE = "external_write"


class ToolStatus(StrEnum):
    """Capability lifecycle and verification status."""

    PLANNED = "planned"
    IMPLEMENTED_UNCONFIGURED = "implemented_unconfigured"
    CONFIGURED_UNVERIFIED = "configured_unverified"
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class ToolRetryPolicy(BaseModel):
    """Tool-specific retry guidance."""

    model_config = ConfigDict(extra="forbid")

    max_attempts: int = Field(default=1, ge=1, le=4)
    retry_on_timeout: bool = False
    retry_on_5xx: bool = False


class ToolResultMetadata(BaseModel):
    """Execution metadata attached to every ToolResult."""

    model_config = ConfigDict(extra="forbid")

    duration_ms: float
    provider: str
    attempt: int = 1
    provider_request_id: str | None = None


class ToolResultError(BaseModel):
    """Sanitized error payload for failed or indeterminate tool invocations."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class ToolResult(BaseModel):
    """Normalized output envelope returned by ToolRegistry.invoke."""

    model_config = ConfigDict(extra="forbid")

    invocation_id: uuid.UUID
    tool_id: str
    status: Literal["succeeded", "failed", "indeterminate"]
    output: dict[str, Any] | None = None
    metadata: ToolResultMetadata
    error: ToolResultError | None = None
