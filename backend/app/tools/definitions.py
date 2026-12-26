"""Authoritative ToolDefinition model shared by compiler and runtime registry."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.tools.schemas import ToolRetryPolicy, ToolSideEffect


class ToolDefinition(BaseModel):
    """Complete metadata and Pydantic contracts for a registered tool."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    id: str
    description: str
    integration: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    required_permissions: list[str] = Field(default_factory=list)
    side_effect: ToolSideEffect
    required_config: list[str] = Field(default_factory=list)
    default_timeout_seconds: int = Field(default=20, ge=1, le=300)
    timeout_seconds_max: int = Field(default=30, ge=1, le=300)
    retry_policy: ToolRetryPolicy = Field(default_factory=ToolRetryPolicy)
    requires_confirmation: bool = False
