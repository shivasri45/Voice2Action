"""Scheduled workflow occurrence dispatcher reusing WorkflowExecutor & RunService."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.engine.preflight import run_preflight_checks
from app.engine.runtime import LocalExecutionManager
from app.models.schedule import (
    OccurrenceStatus,
    ScheduleOccurrence,
    ScheduleStatus,
    WorkflowSchedule,
)
from app.models.workflow import (
    Workflow,
    WorkflowRun,
    WorkflowRunStatus,
    WorkflowVersion,
    WorkflowVersionApproval,
)
from app.scheduler.policies import ACTIVE_RUN_STATUSES
from app.scheduler.triggers import compute_next_run_utc
from app.tools.registry import ToolRegistry

logger = get_logger(__name__)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class ScheduledDispatcher:
    """Atomically claims occurrences and dispatches runs via LocalExecutionManager."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        execution_manager: LocalExecutionManager,
        registry: ToolRegistry,
        settings: Settings,
        verified_integrations: dict[str, bool] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._execution_manager = execution_manager
        self._registry = registry
        self._settings = settings
        self._verified_integrations = verified_integrations

    async def dispatch_occurrence(
        self,
        schedule_id: uuid.UUID,
        scheduled_for: datetime,
    ) -> ScheduleOccurrence | None:
        """Claim and dispatch a single scheduled occurrence with duplicate/overlap safety."""
        scheduled_utc = _as_utc(scheduled_for)

        with self._session_factory() as db:
            schedule = db.get(WorkflowSchedule, schedule_id)
            if schedule is None or schedule.status != ScheduleStatus.ACTIVE.value:
                return None

            workflow = db.get(Workflow, schedule.workflow_id)
            version = db.get(WorkflowVersion, schedule.workflow_version_id)
            if workflow is None or version is None:
                return None

            # Claim occurrence atomically via unique(schedule_id, scheduled_for)
            occurrence = ScheduleOccurrence(
                schedule_id=schedule.id,
                workflow_id=schedule.workflow_id,
                workflow_version_id=schedule.workflow_version_id,
                scheduled_for=scheduled_utc,
                status=OccurrenceStatus.SCHEDULED.value,
            )
            try:
                db.add(occurrence)
                db.commit()
                db.refresh(occurrence)
            except IntegrityError:
                db.rollback()
                existing = db.scalar(
                    select(ScheduleOccurrence).where(
                        ScheduleOccurrence.schedule_id == schedule.id,
                        ScheduleOccurrence.scheduled_for == scheduled_utc,
                    )
                )
                logger.info(
                    "Duplicate scheduled occurrence rejected",
                    extra={
                        "extra_data": {
                            "schedule_id": str(schedule_id),
                            "scheduled_for": scheduled_utc.isoformat(),
                        }
                    },
                )
                return existing

            next_utc = compute_next_run_utc(
                schedule.cron_expression,
                schedule.timezone,
                now=scheduled_utc,
            )
            schedule.last_scheduled_at = scheduled_utc
            schedule.next_run_at = next_utc

            # Check overlap policy (skip_if_running)
            active_run = db.scalar(
                select(WorkflowRun)
                .where(
                    WorkflowRun.workflow_id == workflow.id,
                    WorkflowRun.status.in_(ACTIVE_RUN_STATUSES),
                )
                .limit(1)
            )
            if active_run is not None:
                occurrence.status = OccurrenceStatus.SKIPPED.value
                occurrence.reason = (
                    f"Skipped due to overlap policy 'skip_if_running' "
                    f"(active run {active_run.id})."
                )
                schedule.last_dispatch_outcome = OccurrenceStatus.SKIPPED.value
                db.commit()
                db.refresh(occurrence)
                logger.info(
                    "Scheduled occurrence skipped due to active run",
                    extra={
                        "extra_data": {
                            "schedule_id": str(schedule.id),
                            "occurrence_id": str(occurrence.id),
                            "active_run_id": str(active_run.id),
                        }
                    },
                )
                return occurrence

            # Check approval & preflight
            approval = db.scalar(
                select(WorkflowVersionApproval)
                .where(
                    WorkflowVersionApproval.workflow_version_id == version.id,
                    WorkflowVersionApproval.revoked_at.is_(None),
                )
                .order_by(WorkflowVersionApproval.approved_at.desc())
                .limit(1)
            )
            preflight = run_preflight_checks(
                workflow=workflow,
                version=version,
                approval=approval,
                registry=self._registry,
                settings=self._settings,
                verified_integrations=self._verified_integrations,
            )
            if not preflight.approved or not preflight.ready:
                occurrence.status = OccurrenceStatus.BLOCKED.value
                occurrence.reason = (
                    "; ".join(preflight.errors) or "Preflight or approval failed."
                )
                schedule.last_dispatch_outcome = OccurrenceStatus.BLOCKED.value
                db.commit()
                db.refresh(occurrence)
                logger.warning(
                    "Scheduled occurrence blocked by preflight/approval",
                    extra={
                        "extra_data": {
                            "schedule_id": str(schedule.id),
                            "occurrence_id": str(occurrence.id),
                            "reason": occurrence.reason,
                        }
                    },
                )
                return occurrence

            # Check concurrency limit
            if (
                self._execution_manager.active_count()
                >= self._settings.engine_max_concurrent_runs
            ):
                occurrence.status = OccurrenceStatus.BLOCKED.value
                occurrence.reason = "Maximum concurrent workflow runs reached."
                schedule.last_dispatch_outcome = OccurrenceStatus.BLOCKED.value
                db.commit()
                db.refresh(occurrence)
                return occurrence

            run = WorkflowRun(
                workflow_id=workflow.id,
                workflow_version_id=version.id,
                approval_id=preflight.approval_id,
                status=WorkflowRunStatus.PENDING.value,
                trigger_source="scheduled",
                scheduled_for=scheduled_utc,
            )
            db.add(run)
            db.flush()

            occurrence.status = OccurrenceStatus.DISPATCHED.value
            occurrence.run_id = run.id
            schedule.last_dispatch_outcome = OccurrenceStatus.DISPATCHED.value
            db.commit()
            db.refresh(occurrence)
            run_id = run.id

        self._execution_manager.submit_run(
            run_id,
            verified_integrations=self._verified_integrations,
        )
        logger.info(
            "Scheduled occurrence dispatched",
            extra={
                "extra_data": {
                    "schedule_id": str(schedule_id),
                    "occurrence_id": str(occurrence.id),
                    "run_id": str(run_id),
                    "scheduled_for": scheduled_utc.isoformat(),
                }
            },
        )
        return occurrence
