"""API request and response schemas for scheduling, lifecycle, and reconciliation."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.schedule import OccurrenceStatus, ScheduleStatus


class ScheduleResponse(BaseModel):
    """Persistent workflow schedule representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    cron_expression: str
    timezone: str
    summary: str
    status: ScheduleStatus
    missed_policy: str
    overlap_policy: str
    last_scheduled_at: datetime | None = None
    next_run_at: datetime | None = None
    last_dispatch_outcome: str | None = None
    created_at: datetime
    updated_at: datetime


class ScheduleListResponse(BaseModel):
    """List of persistent workflow schedules."""

    items: list[ScheduleResponse]
    total: int


class ScheduleOccurrenceResponse(BaseModel):
    """Recorded scheduled occurrence and its dispatch outcome."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    schedule_id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    scheduled_for: datetime
    status: OccurrenceStatus
    run_id: uuid.UUID | None = None
    reason: str | None = None
    created_at: datetime


class ScheduleOccurrenceListResponse(BaseModel):
    """Occurrence history for a schedule."""

    schedule_id: uuid.UUID
    items: list[ScheduleOccurrenceResponse]


class SchedulePreviewRequest(BaseModel):
    """Request payload for POST /api/v1/schedules/preview."""

    model_config = ConfigDict(extra="forbid")

    cron: str = Field(..., min_length=9, max_length=100)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    count: int = Field(default=5, ge=1, le=20)


class SchedulePreviewOccurrence(BaseModel):
    """Single previewed occurrence in both UTC and workflow local timezone."""

    utc: str
    local: str


class SchedulePreviewResponse(BaseModel):
    """Response payload for POST /api/v1/schedules/preview."""

    cron: str
    timezone: str
    summary: str
    occurrences: list[SchedulePreviewOccurrence]


class SchedulerStatusResponse(BaseModel):
    """Sanitized operational status of the single-process scheduler."""

    scheduler_enabled: bool
    scheduler_running: bool
    active_schedules: int
    registered_jobs: int
    pending_or_running_runs: int
    last_reconciled_at: datetime | None = None
    last_reconciliation_summary: dict[str, Any] | None = None
