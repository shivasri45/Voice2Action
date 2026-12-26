"""Safe startup reconciliation for interrupted runs and missed occurrences."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.engine.state import validate_run_transition, validate_step_transition
from app.models.schedule import (
    OccurrenceStatus,
    ScheduleOccurrence,
    ScheduleStatus,
    WorkflowSchedule,
)
from app.models.workflow import (
    StepRun,
    StepRunStatus,
    Workflow,
    WorkflowRun,
    WorkflowRunStatus,
    WorkflowStatus,
)
from app.scheduler.policies import ACTIVE_RUN_STATUSES
from app.scheduler.triggers import compute_next_run_utc
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSideEffect

logger = get_logger(__name__)


@dataclass(frozen=True)
class ReconciliationReport:
    """Summary of startup reconciliation actions."""

    reconciled_at: datetime
    interrupted_runs: int
    missed_occurrences: int
    restored_schedules: int


def run_startup_reconciliation(
    *,
    session_factory: sessionmaker[Session],
    registry: ToolRegistry,
    settings: Settings,
    now: datetime | None = None,
) -> ReconciliationReport:
    """Reconcile interrupted runs, missed schedules, and active schedule next_run_at."""
    current = (now or datetime.now(UTC)).astimezone(UTC)
    interrupted_count = 0
    missed_count = 0
    restored_count = 0

    with session_factory() as db:
        # 1. Reconcile non-terminal WorkflowRuns honestly (never auto-replay external writes)
        unfinished_runs = list(
            db.scalars(
                select(WorkflowRun).where(WorkflowRun.status.in_(ACTIVE_RUN_STATUSES))
            ).all()
        )
        for run in unfinished_runs:
            steps = list(
                db.scalars(
                    select(StepRun).where(StepRun.workflow_run_id == run.id)
                ).all()
            )
            has_uncertain_external = False
            for step in steps:
                s_status = StepRunStatus(step.status)
                if s_status == StepRunStatus.RUNNING:
                    defn = registry.get_definition(step.tool_id) if step.tool_id else None
                    if defn and defn.side_effect == ToolSideEffect.EXTERNAL_WRITE:
                        target = StepRunStatus.INDETERMINATE
                        has_uncertain_external = True
                        step.error_category = "interrupted_external_write"
                        step.error_message = (
                            "Server restarted during external write; delivery is uncertain."
                        )
                    else:
                        target = StepRunStatus.INTERRUPTED
                        step.error_category = "interrupted_by_restart"
                        step.error_message = "Step interrupted by server restart."
                    validate_step_transition(s_status, target)
                    step.status = target.value
                    step.completed_at = current
                elif s_status == StepRunStatus.PENDING:
                    validate_step_transition(s_status, StepRunStatus.CANCELLED)
                    step.status = StepRunStatus.CANCELLED.value
                    step.completed_at = current

            r_status = WorkflowRunStatus(run.status)
            target_run = (
                WorkflowRunStatus.INDETERMINATE
                if has_uncertain_external
                else WorkflowRunStatus.INTERRUPTED
            )
            validate_run_transition(r_status, target_run)
            run.status = target_run.value
            run.completed_at = current
            run.error_message = (
                "Run interrupted during external write; manual review required."
                if has_uncertain_external
                else "Run interrupted by application restart; not automatically replayed."
            )
            interrupted_count += 1

        # 2. Reconcile active schedules & record missed occurrences without replaying them
        grace = timedelta(seconds=settings.scheduler_misfire_grace_seconds)
        active_schedules = list(
            db.scalars(
                select(WorkflowSchedule).where(
                    WorkflowSchedule.status == ScheduleStatus.ACTIVE.value
                )
            ).all()
        )
        for sched in active_schedules:
            wf = db.get(Workflow, sched.workflow_id)
            if wf is None or wf.status != WorkflowStatus.ACTIVE.value:
                sched.status = ScheduleStatus.DISABLED.value
                continue

            if sched.next_run_at is not None:
                next_utc = (
                    sched.next_run_at.replace(tzinfo=UTC)
                    if sched.next_run_at.tzinfo is None
                    else sched.next_run_at.astimezone(UTC)
                )
                if next_utc < current - grace:
                    missed_occ = ScheduleOccurrence(
                        schedule_id=sched.id,
                        workflow_id=sched.workflow_id,
                        workflow_version_id=sched.workflow_version_id,
                        scheduled_for=next_utc,
                        status=OccurrenceStatus.MISSED.value,
                        reason="Missed while scheduler was offline (skip_missed_occurrences).",
                    )
                    try:
                        with db.begin_nested():
                            db.add(missed_occ)
                            db.flush()
                        missed_count += 1
                    except IntegrityError:
                        pass
                    sched.last_dispatch_outcome = OccurrenceStatus.MISSED.value

            sched.next_run_at = compute_next_run_utc(
                sched.cron_expression,
                sched.timezone,
                now=current,
            )
            restored_count += 1

        db.commit()

    report = ReconciliationReport(
        reconciled_at=current,
        interrupted_runs=interrupted_count,
        missed_occurrences=missed_count,
        restored_schedules=restored_count,
    )
    logger.info(
        "Startup reconciliation completed",
        extra={
            "extra_data": {
                "interrupted_runs": report.interrupted_runs,
                "missed_occurrences": report.missed_occurrences,
                "restored_schedules": report.restored_schedules,
            }
        },
    )
    return report
