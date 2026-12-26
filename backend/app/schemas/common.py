"""Common API response schemas for health, readiness, and errors."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    """Response payload for GET /api/v1/health."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    service: str
    environment: str


class ReadinessResponse(BaseModel):
    """Response payload for GET /api/v1/ready."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "unavailable"]
    database: Literal["connected", "disconnected"]


class ErrorDetail(BaseModel):
    """Structured error body returned by centralized exception handlers."""

    code: str
    message: str
    details: Any = None
    correlation_id: str | None = None


class ErrorResponse(BaseModel):
    """Top-level error envelope."""

    error: ErrorDetail
