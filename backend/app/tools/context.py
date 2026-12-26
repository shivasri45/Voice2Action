"""Strongly typed execution context for tool invocations."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolExecutionContext(BaseModel):
    """Backend-constructed execution context (never holds raw API credentials)."""

    model_config = ConfigDict(extra="forbid")

    invocation_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    request_id: str = Field(..., min_length=1, max_length=128)
    workflow_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    node_id: str | None = None
    authorized_capabilities: set[str] = Field(default_factory=set)
    execution_mode: Literal["test", "workflow"] = "test"
    approved_destinations: dict[str, str] = Field(default_factory=dict)
    confirmation_token: str | None = None
