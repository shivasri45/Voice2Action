"""Service layer for workflow activation, pause, resume, schedules, and previews."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.compiler.schedule_validator import _describe_cron
from app.core.config import Settings
from app.core.exceptions import ConflictError, DomainValidationError, NotFoundError
from app.engine.exceptions import ApprovalRequiredError, PreflightError
from app.engine.preflight import run_preflight_checks
from app.models.schedule import (
    ScheduleOccurrence,
    ScheduleStatus,
    WorkflowSchedule,
)
from app.models.workflow import (
    Workflow,
    WorkflowRun,
    WorkflowStatus,
    WorkflowVersion,
    WorkflowVersionApproval,
)
from app.scheduler.manager import SchedulerManager
from app.scheduler.policies import ACTIVE_RUN_STATUSES, MissedPolicy, OverlapPolicy
from app.scheduler.triggers import (
    compute_next_occurrences,
    compute_next_run_utc,
    validate_cron_and_timezone,
)
from app.schemas.schedule import (
    ScheduleListResponse,
    ScheduleOccurrenceListResponse,
    ScheduleOccurrenceResponse,
    SchedulePreviewOccurrence,
    SchedulePreviewRequest,
    SchedulePreviewResponse,
    ScheduleResponse,
    SchedulerStatusResponse,
)
from app.schemas.workflow_spec import ScheduledTrigger, WorkflowDefinition
from app.tools.registry import ToolRegistry


def _to_schedule_response(sched: WorkflowSchedule) -> ScheduleResponse:
    return ScheduleResponse(
        id=sched.id,
        workflow_id=sched.workflow_id,
        workflow_version_id=sched.workflow_version_id,
        cron_expression=sched.cron_expression,
        timezone=sched.timezone,
        summary=_describe_cron(sched.cron_expression, sched.timezone),
        status=ScheduleStatus(sched.status),
        missed_policy=sched.missed_policy,
        overlap_policy=sched.overlap_policy,
        last_scheduled_at=sched.last_scheduled_at,
        next_run_at=sched.next_run_at,
        last_dispatch_outcome=sched.last_dispatch_outcome,
        created_at=sched.created_at,
        updated_at=sched.updated_at,
    )


class ScheduleService:
    """Manages workflow scheduling lifecycle and APScheduler synchronization."""

    def __init__(
        self,
        db: Session,
        *,
        registry: ToolRegistry,
        settings: Settings,
        scheduler_manager: SchedulerManager | None = None,
        verified_integrations: dict[str, bool] | None = None,
    ) -> None:
        self.db = db
        self.registry = registry
        self.settings = settings
        self.scheduler_manager = scheduler_manager
        self.verified_integrations = verified_integrations

    def _load_workflow_and_version(
        self, workflow_id: uuid.UUID
    ) -> tuple[Workflow, WorkflowVersion]:
        wf = self.db.get(Workflow, workflow_id)
        if wf is None:
            raise NotFoundError(f"Workflow '{workflow_id}' not found.")
        if wf.current_version_id is None:
            raise DomainValidationError("Workflow has no current version.")
        ver = self.db.get(WorkflowVersion, wf.current_version_id)
        if ver is None:
            raise NotFoundError("Current workflow version not found.")
        return wf, ver

    def _get_latest_approval(self, version_id: uuid.UUID) -> WorkflowVersionApproval | None:
        return self.db.scalar(
            select(WorkflowVersionApproval)
            .where(
                WorkflowVersionApproval.workflow_version_id == version_id,
                WorkflowVersionApproval.revoked_at.is_(None),
            )
            .order_by(WorkflowVersionApproval.approved_at.desc())
            .limit(1)
        )

    def _validate_activation_prerequisites(
        self,
        wf: Workflow,
        ver: WorkflowVersion,
    ) -> tuple[ScheduledTrigger, str]:
        if wf.status == WorkflowStatus.ARCHIVED.value:
            raise ConflictError("Archived workflows cannot be activated.")

        definition = WorkflowDefinition.model_validate(ver.definition)
        if not isinstance(definition.trigger, ScheduledTrigger):
            raise DomainValidationError(
                "Only workflows with a 'schedule' trigger can be activated."
            )

        cron, _tz = validate_cron_and_timezone(
            definition.trigger.cron,
            definition.trigger.timezone,
            min_interval_seconds=self.settings.scheduler_min_interval_seconds,
        )

        approval = self._get_latest_approval(ver.id)
        preflight = run_preflight_checks(
            workflow=wf,
            version=ver,
            approval=approval,
            registry=self.registry,
            settings=self.settings,
            verified_integrations=self.verified_integrations,
        )
        if not preflight.approved:
            raise ApprovalRequiredError(
                "Workflow version must be explicitly approved before activation.",
                details={"errors": preflight.errors},
            )
        if not preflight.ready:
            raise PreflightError(
                "Workflow preflight validation failed.",
                details={"errors": preflight.errors, "warnings": preflight.warnings},
            )
        return definition.trigger, cron

    def activate_workflow(self, workflow_id: uuid.UUID) -> ScheduleResponse:
        """Validate approval/preflight and activate a scheduled workflow."""
        wf, ver = self._load_workflow_and_version(workflow_id)
        trigger, cron = self._validate_activation_prerequisites(wf, ver)

        active_count = (
            self.db.scalar(
                select(func.count())
                .select_from(WorkflowSchedule)
                .where(
                    WorkflowSchedule.status == ScheduleStatus.ACTIVE.value,
                    WorkflowSchedule.workflow_id != wf.id,
                )
            )
            or 0
        )
        if active_count >= self.settings.scheduler_max_active_schedules:
            raise ConflictError(
                f"Maximum active schedules ({self.settings.scheduler_max_active_schedules}) "
                "reached."
            )

        next_utc = compute_next_run_utc(cron, trigger.timezone, now=datetime.now(UTC))
        schedule = self.db.scalar(
            select(WorkflowSchedule).where(WorkflowSchedule.workflow_id == wf.id)
        )
        if schedule is None:
            schedule = WorkflowSchedule(
                workflow_id=wf.id,
                workflow_version_id=ver.id,
                cron_expression=cron,
                timezone=trigger.timezone,
                status=ScheduleStatus.ACTIVE.value,
                missed_policy=MissedPolicy.SKIP_MISSED_OCCURRENCES.value,
                overlap_policy=OverlapPolicy.SKIP_IF_RUNNING.value,
                next_run_at=next_utc,
            )
            self.db.add(schedule)
        else:
            schedule.workflow_version_id = ver.id
            schedule.cron_expression = cron
            schedule.timezone = trigger.timezone
            schedule.status = ScheduleStatus.ACTIVE.value
            schedule.next_run_at = next_utc

        wf.status = WorkflowStatus.ACTIVE.value
        self.db.commit()
        self.db.refresh(schedule)

        if self.scheduler_manager is not None:
            self.scheduler_manager.register_schedule(schedule)
        return _to_schedule_response(schedule)

    def pause_workflow(self, workflow_id: uuid.UUID) -> ScheduleResponse:
        """Pause an active workflow schedule without removing history."""
        wf, _ = self._load_workflow_and_version(workflow_id)
        if wf.status == WorkflowStatus.ARCHIVED.value:
            raise ConflictError("Archived workflows cannot be paused.")

        schedule = self.db.scalar(
            select(WorkflowSchedule).where(WorkflowSchedule.workflow_id == wf.id)
        )
        if schedule is None:
            raise NotFoundError(f"No schedule found for workflow '{workflow_id}'.")

        schedule.status = ScheduleStatus.PAUSED.value
        wf.status = WorkflowStatus.PAUSED.value
        self.db.commit()
        self.db.refresh(schedule)

        if self.scheduler_manager is not None:
            self.scheduler_manager.unregister_schedule(schedule.id)
        return _to_schedule_response(schedule)

    def resume_workflow(self, workflow_id: uuid.UUID) -> ScheduleResponse:
        """Revalidate prerequisites and resume a paused workflow schedule."""
        wf, ver = self._load_workflow_and_version(workflow_id)
        if wf.status == WorkflowStatus.ARCHIVED.value:
            raise ConflictError("Archived workflows cannot be resumed.")
        if wf.status == WorkflowStatus.DRAFT.value:
            raise ConflictError("Draft workflows must be activated rather than resumed.")

        trigger, cron = self._validate_activation_prerequisites(wf, ver)
        schedule = self.db.scalar(
            select(WorkflowSchedule).where(WorkflowSchedule.workflow_id == wf.id)
        )
        if schedule is None:
            raise NotFoundError(f"No schedule found for workflow '{workflow_id}'.")

        schedule.workflow_version_id = ver.id
        schedule.cron_expression = cron
        schedule.timezone = trigger.timezone
        schedule.status = ScheduleStatus.ACTIVE.value
        schedule.next_run_at = compute_next_run_utc(
            cron, trigger.timezone, now=datetime.now(UTC)
        )
        wf.status = WorkflowStatus.ACTIVE.value
        self.db.commit()
        self.db.refresh(schedule)

        if self.scheduler_manager is not None:
            self.scheduler_manager.register_schedule(schedule)
        return _to_schedule_response(schedule)

    def get_workflow_schedule(self, workflow_id: uuid.UUID) -> ScheduleResponse:
        """Return the persistent schedule for a workflow."""
        wf = self.db.get(Workflow, workflow_id)
        if wf is None:
            raise NotFoundError(f"Workflow '{workflow_id}' not found.")
        schedule = self.db.scalar(
            select(WorkflowSchedule).where(WorkflowSchedule.workflow_id == workflow_id)
        )
        if schedule is None:
            raise NotFoundError(f"No schedule found for workflow '{workflow_id}'.")
        return _to_schedule_response(schedule)

    def list_schedules(self) -> ScheduleListResponse:
        """List all persistent workflow schedules."""
        rows = list(
            self.db.scalars(
                select(WorkflowSchedule).order_by(WorkflowSchedule.created_at.desc())
            ).all()
        )
        return ScheduleListResponse(
            items=[_to_schedule_response(s) for s in rows],
            total=len(rows),
        )

    def list_occurrences(
        self,
        schedule_id: uuid.UUID,
        *,
        limit: int = 25,
    ) -> ScheduleOccurrenceListResponse:
        """List recent occurrence records for a schedule."""
        schedule = self.db.get(WorkflowSchedule, schedule_id)
        if schedule is None:
            raise NotFoundError(f"Schedule '{schedule_id}' not found.")
        rows = list(
            self.db.scalars(
                select(ScheduleOccurrence)
                .where(ScheduleOccurrence.schedule_id == schedule_id)
                .order_by(ScheduleOccurrence.scheduled_for.desc())
                .limit(limit)
            ).all()
        )
        return ScheduleOccurrenceListResponse(
            schedule_id=schedule_id,
            items=[ScheduleOccurrenceResponse.model_validate(r) for r in rows],
        )

    def preview_schedule(self, payload: SchedulePreviewRequest) -> SchedulePreviewResponse:
        """Compute upcoming UTC and local timestamps for a cron + IANA timezone."""
        capped_count = min(payload.count, self.settings.scheduler_max_preview_count)
        summary, items = compute_next_occurrences(
            payload.cron,
            payload.timezone,
            count=capped_count,
            min_interval_seconds=self.settings.scheduler_min_interval_seconds,
        )
        return SchedulePreviewResponse(
            cron=payload.cron.strip(),
            timezone=payload.timezone,
            summary=summary,
            occurrences=[
                SchedulePreviewOccurrence(utc=u.isoformat(), local=loc.isoformat())
                for u, loc in items
            ],
        )

    def get_scheduler_status(self) -> SchedulerStatusResponse:
        """Return sanitized operational status for the single-process scheduler."""
        active_schedules = (
            self.db.scalar(
                select(func.count())
                .select_from(WorkflowSchedule)
                .where(WorkflowSchedule.status == ScheduleStatus.ACTIVE.value)
            )
            or 0
        )
        pending_runs = (
            self.db.scalar(
                select(func.count())
                .select_from(WorkflowRun)
                .where(WorkflowRun.status.in_(ACTIVE_RUN_STATUSES))
            )
            or 0
        )

        last_rec = (
            self.scheduler_manager.last_reconciliation
            if self.scheduler_manager is not None
            else None
        )
        return SchedulerStatusResponse(
            scheduler_enabled=self.settings.scheduler_enabled,
            scheduler_running=(
                self.scheduler_manager.is_running()
                if self.scheduler_manager is not None
                else False
            ),
            active_schedules=active_schedules,
            registered_jobs=(
                self.scheduler_manager.job_count() if self.scheduler_manager is not None else 0
            ),
            pending_or_running_runs=pending_runs,
            last_reconciled_at=last_rec.reconciled_at if last_rec else None,
            last_reconciliation_summary=(
                {
                    "interrupted_runs": last_rec.interrupted_runs,
                    "missed_occurrences": last_rec.missed_occurrences,
                    "restored_schedules": last_rec.restored_schedules,
                }
                if last_rec
                else None
            ),
        )
