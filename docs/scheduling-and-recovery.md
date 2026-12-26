# Voice2Action — Automated Scheduling, Persistence & Recovery (Phase 6)

## Architecture

- **APScheduler 3.x (`AsyncIOScheduler`)** runs inside the single-process FastAPI lifespan (`app/scheduler/manager.py`) using `CronTrigger.from_crontab(expr, timezone=ZoneInfo(tz))`, `coalesce=True`, `max_instances=1`, and `misfire_grace_time=SCHEDULER_MISFIRE_GRACE_SECONDS`.
- **Single-Process Limitation**: Only one scheduler-owning Uvicorn worker (`--workers 1`) is supported in this prototype; distributed leader election is not implemented.
- **Database as Source of Truth**: `WorkflowSchedule` and `ScheduleOccurrence` (`app/models/schedule.py`) persist schedule state and atomic occurrence claims (`uq_schedule_occurrences_schedule_for` on `(schedule_id, scheduled_for)`).

## Lifecycle & Version Safety

- **Draft**: Cannot execute automatically.
- **Active**: Requires explicit `WorkflowVersionApproval`, valid 5-field cron + IANA timezone (`>= SCHEDULER_MIN_INTERVAL_SECONDS`), and passing `run_preflight_checks`.
- **Paused / Archived**: Unregisters APScheduler job and prevents future dispatch while preserving run history.
- **Version Modification**: Updating an active workflow's executable definition creates a new immutable `WorkflowVersion`, pauses the workflow, disables the obsolete schedule, and requires explicit re-approval before re-activation.

## Policies & Startup Reconciliation

- **Overlap Policy (`skip_if_running`)**: If an active (`pending` or `running`) `WorkflowRun` exists for the workflow, the new occurrence is recorded as `skipped` without queuing overlapping runs.
- **Missed Execution Policy (`skip_missed_occurrences`)**: Missed occurrences while offline are recorded as `missed` during startup reconciliation (`app/scheduler/reconciliation.py`) and never replayed automatically, preventing bursts of duplicate external notifications.
- **Restart Recovery**: Non-terminal runs on startup are marked `interrupted` (or `indeterminate` if an `external_write` step like `telegram.send_message` was `running`), preserving completed step records without unsafe automatic replay.
