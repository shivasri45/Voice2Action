"""Workflow management endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.workflow import WorkflowStatus
from app.scheduler.manager import SchedulerManager
from app.schemas.workflow_api import (
    PaginatedWorkflowListResponse,
    PaginatedWorkflowVersionListResponse,
    WorkflowCreateRequest,
    WorkflowDetailResponse,
    WorkflowResponse,
    WorkflowUpdateRequest,
)
from app.services.workflow_service import WorkflowService

router = APIRouter(prefix="/workflows", tags=["workflows"])


def get_workflow_service(
    request: Request,
    db: Session = Depends(get_db),
) -> WorkflowService:
    """Dependency providing a WorkflowService bound to the request DB session."""
    scheduler_manager: SchedulerManager | None = getattr(
        request.app.state, "scheduler_manager", None
    )
    return WorkflowService(db, scheduler_manager=scheduler_manager)


@router.post(
    "",
    response_model=WorkflowDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workflow(
    payload: WorkflowCreateRequest,
    service: WorkflowService = Depends(get_workflow_service),
) -> WorkflowDetailResponse:
    """Create a new draft workflow with an initial immutable version."""
    return service.create_workflow(payload)


@router.get("", response_model=PaginatedWorkflowListResponse)
def list_workflows(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    workflow_status: WorkflowStatus | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    service: WorkflowService = Depends(get_workflow_service),
) -> PaginatedWorkflowListResponse:
    """List workflows with bounded pagination."""
    return service.list_workflows(
        limit=limit,
        offset=offset,
        status=workflow_status,
        include_archived=include_archived,
    )


@router.get("/{workflow_id}", response_model=WorkflowDetailResponse)
def get_workflow(
    workflow_id: uuid.UUID,
    service: WorkflowService = Depends(get_workflow_service),
) -> WorkflowDetailResponse:
    """Retrieve a workflow and its current immutable definition."""
    return service.get_workflow(workflow_id)


@router.patch("/{workflow_id}", response_model=WorkflowDetailResponse)
def update_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowUpdateRequest,
    service: WorkflowService = Depends(get_workflow_service),
) -> WorkflowDetailResponse:
    """Update workflow metadata and create a new version if definition changed."""
    return service.update_workflow(workflow_id, payload)


@router.delete("/{workflow_id}", response_model=WorkflowResponse)
def archive_workflow(
    workflow_id: uuid.UUID,
    service: WorkflowService = Depends(get_workflow_service),
) -> WorkflowResponse:
    """Archive a workflow instead of performing destructive deletion."""
    return service.archive_workflow(workflow_id)


@router.get(
    "/{workflow_id}/versions",
    response_model=PaginatedWorkflowVersionListResponse,
)
def list_workflow_versions(
    workflow_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: WorkflowService = Depends(get_workflow_service),
) -> PaginatedWorkflowVersionListResponse:
    """List immutable versions of a workflow."""
    return service.list_workflow_versions(
        workflow_id=workflow_id,
        limit=limit,
        offset=offset,
    )
