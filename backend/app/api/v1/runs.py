"""Workflow approval, preflight, and manual execution run API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.engine.preflight import PreflightCheckResult
from app.engine.runtime import LocalExecutionManager
from app.models.workflow import WorkflowRunStatus
from app.schemas.run_api import (
    CancelRunResponse,
    PaginatedWorkflowRunListResponse,
    StepRunListResponse,
    WorkflowRunAcceptedResponse,
    WorkflowRunCreateRequest,
    WorkflowRunResponse,
    WorkflowVersionApprovalRequest,
    WorkflowVersionApprovalResponse,
)
from app.services.integration_service import IntegrationService
from app.services.run_service import RunService
from app.tools.registry import ToolRegistry

router = APIRouter(tags=["runs"])


def get_run_service(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RunService:
    """Dependency constructing RunService with app-scoped registry and runtime."""
    registry: ToolRegistry = request.app.state.tool_registry
    integration_service: IntegrationService = request.app.state.integration_service
    execution_manager: LocalExecutionManager | None = getattr(
        request.app.state, "execution_manager", None
    )
    return RunService(
        db,
        registry=registry,
        settings=settings,
        execution_manager=execution_manager,
        verified_integrations=integration_service.verified_map(),
    )


@router.post(
    "/workflows/{workflow_id}/approve",
    response_model=WorkflowVersionApprovalResponse,
    status_code=status.HTTP_201_CREATED,
)
def approve_workflow_version(
    workflow_id: uuid.UUID,
    payload: WorkflowVersionApprovalRequest,
    service: RunService = Depends(get_run_service),
) -> WorkflowVersionApprovalResponse:
    """Review and approve an exact immutable workflow version for manual execution."""
    return service.approve_version(workflow_id, payload)


@router.get(
    "/workflows/{workflow_id}/preflight",
    response_model=PreflightCheckResult,
)
def preflight_workflow(
    workflow_id: uuid.UUID,
    workflow_version_id: uuid.UUID | None = Query(default=None),
    service: RunService = Depends(get_run_service),
) -> PreflightCheckResult:
    """Run deterministic preflight checks for a workflow version."""
    return service.get_preflight(workflow_id, workflow_version_id)


@router.post(
    "/workflows/{workflow_id}/runs",
    response_model=WorkflowRunAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_workflow_run(
    workflow_id: uuid.UUID,
    payload: WorkflowRunCreateRequest,
    service: RunService = Depends(get_run_service),
) -> WorkflowRunAcceptedResponse:
    """Queue a manual execution run for an approved immutable workflow version."""
    return service.create_manual_run(workflow_id, payload)


@router.get(
    "/workflows/{workflow_id}/runs",
    response_model=PaginatedWorkflowRunListResponse,
)
def list_workflow_runs(
    workflow_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: RunService = Depends(get_run_service),
) -> PaginatedWorkflowRunListResponse:
    """List execution runs for a workflow."""
    return service.list_runs(workflow_id, limit=limit, offset=offset)


@router.get("/runs", response_model=PaginatedWorkflowRunListResponse)
def list_all_runs(
    workflow_id: uuid.UUID | None = Query(default=None),
    run_status: WorkflowRunStatus | None = Query(default=None, alias="status"),
    trigger_source: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: RunService = Depends(get_run_service),
) -> PaginatedWorkflowRunListResponse:
    """List execution runs across workflows with optional filters."""
    return service.list_all_runs(
        workflow_id=workflow_id,
        run_status=run_status,
        trigger_source=trigger_source,
        limit=limit,
        offset=offset,
    )


@router.get("/runs/{run_id}", response_model=WorkflowRunResponse)
def get_workflow_run(
    run_id: uuid.UUID,
    service: RunService = Depends(get_run_service),
) -> WorkflowRunResponse:
    """Retrieve a single workflow run."""
    return service.get_run(run_id)


@router.get("/runs/{run_id}/steps", response_model=StepRunListResponse)
def get_workflow_run_steps(
    run_id: uuid.UUID,
    service: RunService = Depends(get_run_service),
) -> StepRunListResponse:
    """Retrieve step execution attempts for a workflow run."""
    return service.list_step_runs(run_id)


@router.post("/runs/{run_id}/cancel", response_model=CancelRunResponse)
def cancel_workflow_run(
    run_id: uuid.UUID,
    service: RunService = Depends(get_run_service),
) -> CancelRunResponse:
    """Request cooperative cancellation of a workflow run."""
    return service.cancel_run(run_id)
