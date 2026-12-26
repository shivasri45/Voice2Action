"""Single-process APScheduler 3.x lifecycle manager."""

import uuid
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.engine.runtime import LocalExecutionManager
from app.models.schedule import ScheduleStatus, WorkflowSchedule
from app.scheduler.dispatcher import ScheduledDispatcher
from app.scheduler.reconciliation import ReconciliationReport, run_startup_reconciliation
from app.scheduler.triggers import build_apscheduler_cron_trigger
from app.tools.registry import ToolRegistry

logger = get_logger(__name__)


class SchedulerManager:
    """Manages the single-process AsyncIOScheduler and database job reconciliation."""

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
        self.dispatcher = ScheduledDispatcher(
            session_factory=session_factory,
            execution_manager=execution_manager,
            registry=registry,
            settings=settings,
            verified_integrations=verified_integrations,
        )
        self._scheduler: AsyncIOScheduler | None = None
        self.last_reconciliation: ReconciliationReport | None = None

    def startup(self) -> ReconciliationReport:
        """Run startup reconciliation and start APScheduler if enabled."""
        report = run_startup_reconciliation(
            session_factory=self._session_factory,
            registry=self._registry,
            settings=self._settings,
        )
        self.last_reconciliation = report

        if not self._settings.scheduler_enabled:
            logger.info("Scheduler disabled via SCHEDULER_ENABLED=false")
            return report

        self._scheduler = AsyncIOScheduler(timezone=UTC)
        with self._session_factory() as db:
            active_schedules = list(
                db.scalars(
                    select(WorkflowSchedule).where(
                        WorkflowSchedule.status == ScheduleStatus.ACTIVE.value
                    )
                ).all()
            )
            for sched in active_schedules:
                self._add_or_replace_job(sched)

        self._scheduler.start()
        logger.info(
            "APScheduler started",
            extra={"extra_data": {"active_jobs": len(self._scheduler.get_jobs())}},
        )
        return report

    def _job_id(self, schedule_id: uuid.UUID) -> str:
        return f"workflow-schedule-{schedule_id}"

    def _add_or_replace_job(self, schedule: WorkflowSchedule) -> None:
        if self._scheduler is None:
            return
        trigger = build_apscheduler_cron_trigger(schedule.cron_expression, schedule.timezone)
        sched_id = schedule.id

        async def _job_callback() -> None:
            await self.dispatcher.dispatch_occurrence(
                sched_id,
                datetime.now(UTC).replace(second=0, microsecond=0),
            )

        self._scheduler.add_job(
            _job_callback,
            trigger=trigger,
            id=self._job_id(sched_id),
            replace_existing=True,
            coalesce=True,
            misfire_grace_time=self._settings.scheduler_misfire_grace_seconds,
            max_instances=1,
        )

    def register_schedule(self, schedule: WorkflowSchedule) -> None:
        """Register or update an active schedule job in APScheduler."""
        if self._scheduler is None or not self._settings.scheduler_enabled:
            return
        self._add_or_replace_job(schedule)

    def unregister_schedule(self, schedule_id: uuid.UUID) -> None:
        """Remove a schedule job from APScheduler if present."""
        if self._scheduler is None:
            return
        job_id = self._job_id(schedule_id)
        if self._scheduler.get_job(job_id) is not None:
            self._scheduler.remove_job(job_id)

    def is_running(self) -> bool:
        """Return True if APScheduler is currently running."""
        return bool(self._scheduler is not None and self._scheduler.running)

    def job_count(self) -> int:
        """Return number of registered APScheduler jobs."""
        if self._scheduler is None:
            return 0
        return len(self._scheduler.get_jobs())

    def shutdown(self) -> None:
        """Shut down APScheduler cleanly without waiting for external jobs."""
        if self._scheduler is not None and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            logger.info("APScheduler shut down")
        self._scheduler = None
