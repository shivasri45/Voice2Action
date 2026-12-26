"""Integration status and connection verification endpoints."""

from typing import Literal

from fastapi import APIRouter, Depends, Request

from app.services.integration_service import (
    IntegrationListResponse,
    IntegrationService,
    IntegrationStatusItem,
)
from app.tools.registry import ToolRegistry

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _get_integration_service(request: Request) -> IntegrationService:
    return request.app.state.integration_service


def _get_tool_registry(request: Request) -> ToolRegistry:
    return request.app.state.tool_registry


@router.get("", response_model=IntegrationListResponse)
def list_integrations(
    service: IntegrationService = Depends(_get_integration_service),
    registry: ToolRegistry = Depends(_get_tool_registry),
) -> IntegrationListResponse:
    """Return sanitized integration configuration and verification statuses."""
    return IntegrationListResponse(integrations=service.list_integrations(registry))


@router.post("/{integration_id}/test", response_model=IntegrationStatusItem)
async def test_integration(
    integration_id: Literal["github", "telegram", "sarvam", "utility"],
    service: IntegrationService = Depends(_get_integration_service),
    registry: ToolRegistry = Depends(_get_tool_registry),
) -> IntegrationStatusItem:
    """Verify integration connectivity without sending external messages."""
    return await service.test_integration(integration_id, registry)
