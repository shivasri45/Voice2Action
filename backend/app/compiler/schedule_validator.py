"""Deterministic schedule and cron validation with controllable clock."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import CroniterBadCronError, CroniterBadDateError, croniter

from app.compiler.schemas import SchedulePreview, ValidationIssue
from app.schemas.workflow_spec import ManualTrigger, ScheduledTrigger, TriggerSpec


def _describe_cron(cron: str, timezone: str) -> str:
    parts = cron.strip().split()
    if len(parts) != 5:
        return f"Cron '{cron}' ({timezone})"
    minute, hour, dom, month, dow = parts
    if dom == "*" and month == "*" and dow == "*" and minute.isdigit() and hour.isdigit():
        return f"Daily at {int(hour):02d}:{int(minute):02d} ({timezone})"
    if dom == "*" and month == "*" and dow != "*" and minute.isdigit() and hour.isdigit():
        return f"Weekly (day {dow}) at {int(hour):02d}:{int(minute):02d} ({timezone})"
    if dom != "*" and month == "*" and dow == "*" and minute.isdigit() and hour.isdigit():
        return f"Monthly (day {dom}) at {int(hour):02d}:{int(minute):02d} ({timezone})"
    return f"Cron '{cron}' ({timezone})"


def validate_schedule_trigger(
    trigger: TriggerSpec,
    *,
    now: datetime | None = None,
    preview_count: int = 3,
) -> tuple[list[ValidationIssue], SchedulePreview | None]:
    """Validate trigger scheduling and compute upcoming run previews."""
    if isinstance(trigger, ManualTrigger):
        return [], None

    assert isinstance(trigger, ScheduledTrigger)
    issues: list[ValidationIssue] = []

    try:
        tz = ZoneInfo(trigger.timezone)
    except ZoneInfoNotFoundError:
        issues.append(
            ValidationIssue(
                code="invalid_timezone",
                path="trigger.timezone",
                message=f"Invalid IANA timezone '{trigger.timezone}'.",
            )
        )
        return issues, None

    cron_expr = trigger.cron.strip()
    if len(cron_expr.split()) != 5 or not croniter.is_valid(cron_expr):
        issues.append(
            ValidationIssue(
                code="invalid_cron",
                path="trigger.cron",
                message=f"Invalid 5-field cron expression '{cron_expr}'.",
            )
        )
        return issues, None

    base_time = (now or datetime.now(UTC)).astimezone(tz)
    next_runs: list[str] = []
    try:
        iterator = croniter(cron_expr, base_time)
        for _ in range(preview_count):
            nxt = iterator.get_next(datetime)
            next_runs.append(nxt.isoformat())
    except (CroniterBadCronError, CroniterBadDateError, ValueError) as exc:
        issues.append(
            ValidationIssue(
                code="impossible_schedule",
                path="trigger.cron",
                message=f"Schedule cannot produce valid future runs: {exc}",
            )
        )
        return issues, None

    preview = SchedulePreview(
        cron=cron_expr,
        timezone=trigger.timezone,
        summary=_describe_cron(cron_expr, trigger.timezone),
        next_runs=next_runs,
    )
    return issues, preview
