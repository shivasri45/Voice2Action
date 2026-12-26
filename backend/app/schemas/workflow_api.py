"""API request and response schemas for workflow management."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.workflow import WorkflowStatus
from app.schemas.workflow_spec import WorkflowDefinition


class WorkflowCreateRequest(BaseModel):
    """Request payload for creating a new draft workflow."""

    model_config = ConfigDict(extra="forbid")

    definition: WorkflowDefinition


class WorkflowUpdateRequest(BaseModel):
    """Request payload for updating workflow metadata and/or definition."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    definition: WorkflowDefinition | None = None


class WorkflowVersionResponse(BaseModel):
    """Immutable workflow version representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_id: uuid.UUID
    version_number: int
    definition: dict[str, Any]
    created_at: datetime


class WorkflowResponse(BaseModel):
    """Workflow summary and current version reference."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    status: WorkflowStatus
    current_version_id: uuid.UUID | None
    current_version_number: int | None = None
    created_at: datetime
    updated_at: datetime


class WorkflowDetailResponse(WorkflowResponse):
    """Detailed workflow response including the current immutable definition."""

    current_definition: dict[str, Any] | None = None


class PaginatedWorkflowListResponse(BaseModel):
    """Paginated list of workflows."""

    items: list[WorkflowResponse]
    total: int
    limit: int
    offset: int


class PaginatedWorkflowVersionListResponse(BaseModel):
    """Paginated list of immutable workflow versions."""

    items: list[WorkflowVersionResponse]
    total: int
    limit: int
    offset: int
