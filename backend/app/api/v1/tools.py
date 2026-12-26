"""Controlled local tool testing endpoints (disabled unless explicitly enabled)."""

from typing import Any

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.logging import correlation_id_ctx
from app.services.integration_service import IntegrationService
from app.tools.context import ToolExecutionContext
from app.tools.exceptions import ToolNotFoundError
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolResult

router = APIRouter(prefix="/tools", tags=["tools"])


class ToolTestRequest(BaseModel):
    """Request payload for POST /api/v1/tools/{tool_id}/test."""

    model_config = ConfigDict(extra="forbid")

    params: dict[str, Any] = Field(default_factory=dict)
    confirmation_token: str | None = None


class ToolConfirmRequest(BaseModel):
    """Request payload for issuing a single-use side-effect confirmation token."""

    model_config = ConfigDict(extra="forbid")

    params: dict[str, Any] = Field(default_factory=dict)


class ToolConfirmResponse(BaseModel):
    """Single-use confirmation token bound to exact tool, destination, and params."""

    model_config = ConfigDict(extra="forbid")

    confirmation_token: str
    expires_in_seconds: float
    destination: str
    tool_id: str


def _ensure_local_testing_enabled(settings: Settings) -> None:
    if not settings.enable_local_tool_testing:
        raise AppError(
            "Local tool testing is disabled. Set ENABLE_LOCAL_TOOL_TESTING=true in dev.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="local_tool_testing_disabled",
        )


@router.post("/{tool_id}/confirm", response_model=ToolConfirmResponse)
def confirm_tool_test(
    tool_id: str,
    payload: ToolConfirmRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> ToolConfirmResponse:
    """Issue a short-lived confirmation token for side-effect tool testing."""
    _ensure_local_testing_enabled(settings)
    registry: ToolRegistry = request.app.state.tool_registry
    definition = registry.get_definition(tool_id)
    if definition is None:
        raise ToolNotFoundError(tool_id)

    validated = definition.input_model.model_validate(payload.params)
    destination = settings.telegram_allowed_chat_id or ""
    token, ttl = registry.confirmations.issue(
        tool_id=tool_id,
        destination=destination,
        params=validated.model_dump(mode="json", exclude_none=True),
    )
    return ToolConfirmResponse(
        confirmation_token=token,
        expires_in_seconds=ttl,
        destination=destination,
        tool_id=tool_id,
    )


@router.post("/{tool_id}/test", response_model=ToolResult)
async def test_tool(
    tool_id: str,
    payload: ToolTestRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> ToolResult:
    """Execute a registered tool in controlled local test mode."""
    _ensure_local_testing_enabled(settings)
    registry: ToolRegistry = request.app.state.tool_registry
    integration_service: IntegrationService = request.app.state.integration_service

    definition = registry.get_definition(tool_id)
    if definition is None:
        raise ToolNotFoundError(tool_id)

    # Backend-constructed execution context (never trusts client-supplied permissions)
    context = ToolExecutionContext(
        request_id=correlation_id_ctx.get() or "local-test",
        authorized_capabilities=set(definition.required_permissions),
        execution_mode="test",
        approved_destinations=(
            {"telegram": settings.telegram_allowed_chat_id}
            if settings.telegram_allowed_chat_id
            else {}
        ),
        confirmation_token=payload.confirmation_token,
    )
    return await registry.invoke(
        tool_id=tool_id,
        params=payload.params,
        context=context,
        settings=settings,
        verified_integrations=integration_service.verified_map(),
    )
