"""API request and response schemas for workflow approvals and execution runs."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.workflow import StepRunStatus, WorkflowRunStatus


class WorkflowVersionApprovalRequest(BaseModel):
    """Request payload for approving a specific immutable workflow version."""

    model_config = ConfigDict(extra="forbid")

    workflow_version_id: uuid.UUID | None = None
    acknowledge_external_side_effects: bool = False


class WorkflowVersionApprovalResponse(BaseModel):
    """Backend-validated approval record bound to an immutable workflow version."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    approved_tools: list[str]
    approved_capabilities: list[str]
    approved_destinations: dict[str, str]
    side_effect_boundaries: dict[str, Any]
    approved_at: datetime
    revoked_at: datetime | None = None


class WorkflowRunCreateRequest(BaseModel):
    """Request payload for POST /api/v1/workflows/{workflow_id}/runs."""

    model_config = ConfigDict(extra="forbid")

    workflow_version_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class WorkflowRunAcceptedResponse(BaseModel):
    """202 Accepted response when a manual workflow run is queued."""

    model_config = ConfigDict(extra="forbid")

    run_id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    status: WorkflowRunStatus


class WorkflowRunResponse(BaseModel):
    """Detailed workflow run status and metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    approval_id: uuid.UUID | None = None
    status: WorkflowRunStatus
    trigger_source: str
    scheduled_for: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancellation_requested_at: datetime | None = None
    error_message: str | None = None
    execution_metadata: dict[str, Any] | None = None
    created_at: datetime


class PaginatedWorkflowRunListResponse(BaseModel):
    """Paginated list of workflow runs."""

    items: list[WorkflowRunResponse]
    total: int
    limit: int
    offset: int


class StepRunResponse(BaseModel):
    """Persisted node execution attempt record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_run_id: uuid.UUID
    node_id: str
    tool_id: str | None = None
    status: StepRunStatus
    attempt_number: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    input_metadata: dict[str, Any] | None = None
    output_metadata: dict[str, Any] | None = None
    error_category: str | None = None
    error_message: str | None = None
    provider_request_id: str | None = None
    created_at: datetime


class StepRunListResponse(BaseModel):
    """Ordered list of step execution attempts for a workflow run."""

    run_id: uuid.UUID
    items: list[StepRunResponse]


class CancelRunResponse(BaseModel):
    """Response payload for POST /api/v1/runs/{run_id}/cancel."""

    model_config = ConfigDict(extra="forbid")

    run_id: uuid.UUID
    status: WorkflowRunStatus
    cancellation_requested: bool
    cancellation_requested_at: datetime | None = None
    message: str
