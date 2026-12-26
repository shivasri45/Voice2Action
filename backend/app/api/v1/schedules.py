"""Scheduling, workflow lifecycle, and scheduler status API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.scheduler.manager import SchedulerManager
from app.schemas.schedule import (
    ScheduleListResponse,
    ScheduleOccurrenceListResponse,
    SchedulePreviewRequest,
    SchedulePreviewResponse,
    ScheduleResponse,
    SchedulerStatusResponse,
)
from app.services.integration_service import IntegrationService
from app.services.schedule_service import ScheduleService
from app.tools.registry import ToolRegistry

router = APIRouter(tags=["schedules"])


def get_schedule_service(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ScheduleService:
    """Dependency constructing ScheduleService with app-scoped scheduler manager."""
    registry: ToolRegistry = request.app.state.tool_registry
    integration_service: IntegrationService = request.app.state.integration_service
    scheduler_manager: SchedulerManager | None = getattr(
        request.app.state, "scheduler_manager", None
    )
    return ScheduleService(
        db,
        registry=registry,
        settings=settings,
        scheduler_manager=scheduler_manager,
        verified_integrations=integration_service.verified_map(),
    )


@router.get("/schedules", response_model=ScheduleListResponse)
def list_schedules(
    service: ScheduleService = Depends(get_schedule_service),
) -> ScheduleListResponse:
    """List all persistent workflow schedules."""
    return service.list_schedules()


@router.get("/workflows/{workflow_id}/schedule", response_model=ScheduleResponse)
def get_workflow_schedule(
    workflow_id: uuid.UUID,
    service: ScheduleService = Depends(get_schedule_service),
) -> ScheduleResponse:
    """Retrieve the persistent schedule for a workflow."""
    return service.get_workflow_schedule(workflow_id)


@router.post("/workflows/{workflow_id}/activate", response_model=ScheduleResponse)
def activate_workflow(
    workflow_id: uuid.UUID,
    service: ScheduleService = Depends(get_schedule_service),
) -> ScheduleResponse:
    """Activate an approved scheduled workflow."""
    return service.activate_workflow(workflow_id)


@router.post("/workflows/{workflow_id}/pause", response_model=ScheduleResponse)
def pause_workflow(
    workflow_id: uuid.UUID,
    service: ScheduleService = Depends(get_schedule_service),
) -> ScheduleResponse:
    """Pause an active scheduled workflow."""
    return service.pause_workflow(workflow_id)


@router.post("/workflows/{workflow_id}/resume", response_model=ScheduleResponse)
def resume_workflow(
    workflow_id: uuid.UUID,
    service: ScheduleService = Depends(get_schedule_service),
) -> ScheduleResponse:
    """Revalidate prerequisites and resume a paused scheduled workflow."""
    return service.resume_workflow(workflow_id)


@router.post("/schedules/preview", response_model=SchedulePreviewResponse)
def preview_schedule(
    payload: SchedulePreviewRequest,
    service: ScheduleService = Depends(get_schedule_service),
) -> SchedulePreviewResponse:
    """Preview upcoming UTC and local occurrence timestamps for a cron schedule."""
    return service.preview_schedule(payload)


@router.get(
    "/schedules/{schedule_id}/occurrences",
    response_model=ScheduleOccurrenceListResponse,
)
def list_schedule_occurrences(
    schedule_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=100),
    service: ScheduleService = Depends(get_schedule_service),
) -> ScheduleOccurrenceListResponse:
    """List recorded occurrences for a workflow schedule."""
    return service.list_occurrences(schedule_id, limit=limit)


@router.get("/scheduler/status", response_model=SchedulerStatusResponse)
def get_scheduler_status(
    service: ScheduleService = Depends(get_schedule_service),
) -> SchedulerStatusResponse:
    """Return sanitized operational status of the single-process scheduler."""
    return service.get_scheduler_status()
