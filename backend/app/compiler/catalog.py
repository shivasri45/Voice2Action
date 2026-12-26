"""Compiler view over the single authoritative ToolRegistry."""

from functools import lru_cache
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings, get_settings
from app.integrations.github.client import GitHubClient
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.telegram.client import TelegramClient
from app.tools.builtin import build_tool_registry
from app.tools.definitions import ToolDefinition
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSideEffect, ToolStatus


class ToolCapability(BaseModel):
    """Sanitized metadata describing a single workflow action tool."""

    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    integration: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    required_permissions: list[str] = Field(default_factory=list)
    side_effect: ToolSideEffect
    required_config: list[str] = Field(default_factory=list)
    status: ToolStatus = ToolStatus.PLANNED
    timeout_seconds_max: int = Field(default=30, ge=1, le=300)
    retryable: bool = True


@lru_cache(maxsize=1)
def _default_registry() -> ToolRegistry:
    settings = get_settings()
    return build_tool_registry(
        settings=settings,
        sarvam_http_client=SarvamHttpClient(settings),
        github_client=GitHubClient(settings),
        telegram_client=TelegramClient(settings),
    )


def _to_capability(
    definition: ToolDefinition,
    *,
    registry: ToolRegistry,
    settings: Settings,
    verified_integrations: dict[str, bool] | None = None,
) -> ToolCapability:
    status = registry.resolve_status(
        definition.id,
        settings=settings,
        verified_integrations=verified_integrations,
    )
    return ToolCapability(
        id=definition.id,
        description=definition.description,
        integration=definition.integration,
        input_schema=definition.input_schema,
        output_schema=definition.output_schema,
        required_permissions=list(definition.required_permissions),
        side_effect=definition.side_effect,
        required_config=list(definition.required_config),
        status=status,
        timeout_seconds_max=definition.timeout_seconds_max,
        retryable=definition.retry_policy.max_attempts > 1,
    )


def get_tool_capability(
    tool_id: str,
    *,
    registry: ToolRegistry | None = None,
    settings: Settings | None = None,
    verified_integrations: dict[str, bool] | None = None,
) -> ToolCapability | None:
    """Return tool capability metadata from the authoritative ToolRegistry."""
    active_registry = registry or _default_registry()
    active_settings = settings or get_settings()
    definition = active_registry.get_definition(tool_id)
    if definition is None:
        return None
    return _to_capability(
        definition,
        registry=active_registry,
        settings=active_settings,
        verified_integrations=verified_integrations,
    )


def list_tool_capabilities(
    *,
    registry: ToolRegistry | None = None,
    settings: Settings | None = None,
    verified_integrations: dict[str, bool] | None = None,
) -> list[ToolCapability]:
    """Return all registered tool capabilities in deterministic order."""
    active_registry = registry or _default_registry()
    active_settings = settings or get_settings()
    return [
        _to_capability(
            defn,
            registry=active_registry,
            settings=active_settings,
            verified_integrations=verified_integrations,
        )
        for defn in active_registry.list_definitions()
    ]
