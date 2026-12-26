"""SQLAlchemy ORM models for persistent workflow schedules and occurrences."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.workflow import Workflow, WorkflowRun, WorkflowVersion, utc_now


class ScheduleStatus(StrEnum):
    """Lifecycle status of a persistent workflow schedule."""

    ACTIVE = "active"
    PAUSED = "paused"
    DISABLED = "disabled"


class OccurrenceStatus(StrEnum):
    """Dispatch outcome status for a deterministic scheduled occurrence."""

    SCHEDULED = "scheduled"
    DISPATCHED = "dispatched"
    SKIPPED = "skipped"
    MISSED = "missed"
    BLOCKED = "blocked"
    FAILED = "failed"


class WorkflowSchedule(Base):
    """Persistent schedule bound to an exact approved WorkflowVersion."""

    __tablename__ = "workflow_schedules"
    __table_args__ = (
        UniqueConstraint("workflow_id", name="uq_workflow_schedules_workflow_id"),
        Index("ix_workflow_schedules_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workflow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflows.id", ondelete="CASCADE"),
        nullable=False,
    )
    workflow_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cron_expression: Mapped[str] = mapped_column(String(100), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ScheduleStatus.PAUSED.value
    )
    missed_policy: Mapped[str] = mapped_column(
        String(50), nullable=False, default="skip_missed_occurrences"
    )
    overlap_policy: Mapped[str] = mapped_column(
        String(50), nullable=False, default="skip_if_running"
    )
    last_scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_dispatch_outcome: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    workflow: Mapped["Workflow"] = relationship("Workflow")
    workflow_version: Mapped["WorkflowVersion"] = relationship("WorkflowVersion")
    occurrences: Mapped[list["ScheduleOccurrence"]] = relationship(
        "ScheduleOccurrence",
        back_populates="schedule",
        cascade="all, delete-orphan",
    )


class ScheduleOccurrence(Base):
    """Atomic duplicate-protected record for a single scheduled occurrence."""

    __tablename__ = "schedule_occurrences"
    __table_args__ = (
        UniqueConstraint(
            "schedule_id",
            "scheduled_for",
            name="uq_schedule_occurrences_schedule_for",
        ),
        Index("ix_schedule_occurrences_schedule_id_created", "schedule_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    schedule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_schedules.id", ondelete="CASCADE"),
        nullable=False,
    )
    workflow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflows.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workflow_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    scheduled_for: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=OccurrenceStatus.SCHEDULED.value, index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    schedule: Mapped["WorkflowSchedule"] = relationship(
        "WorkflowSchedule", back_populates="occurrences"
    )
    run: Mapped["WorkflowRun | None"] = relationship("WorkflowRun")
