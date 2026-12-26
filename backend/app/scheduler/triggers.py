"""Cron and IANA timezone validation, preview generation, and APScheduler trigger builder."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.triggers.cron import CronTrigger
from croniter import CroniterBadCronError, CroniterBadDateError, croniter

from app.compiler.schedule_validator import _describe_cron
from app.core.exceptions import DomainValidationError


def validate_cron_and_timezone(
    cron_expression: str,
    timezone: str,
    *,
    min_interval_seconds: int = 300,
    now: datetime | None = None,
) -> tuple[str, ZoneInfo]:
    """Validate 5-field cron, IANA timezone, and minimum interval."""
    cron = cron_expression.strip()
    if len(cron.split()) != 5 or not croniter.is_valid(cron):
        raise DomainValidationError(f"Invalid 5-field cron expression '{cron}'.")

    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise DomainValidationError(f"Invalid IANA timezone '{timezone}'.") from exc

    base_utc = (now or datetime.now(UTC)).astimezone(UTC)
    base_local = base_utc.astimezone(tz)
    try:
        it = croniter(cron, base_local)
        first = it.get_next(datetime)
        second = it.get_next(datetime)
    except (CroniterBadCronError, CroniterBadDateError, ValueError) as exc:
        raise DomainValidationError(f"Schedule cannot produce valid runs: {exc}") from exc

    interval_seconds = (second.astimezone(UTC) - first.astimezone(UTC)).total_seconds()
    if interval_seconds < min_interval_seconds:
        raise DomainValidationError(
            f"Schedule interval ({int(interval_seconds)}s) is below minimum allowed "
            f"({min_interval_seconds}s)."
        )
    return cron, tz


def compute_next_occurrences(
    cron_expression: str,
    timezone: str,
    *,
    count: int = 5,
    min_interval_seconds: int = 300,
    now: datetime | None = None,
) -> tuple[str, list[tuple[datetime, datetime]]]:
    """Return human summary and list of (utc_dt, local_dt) future occurrences."""
    cron, tz = validate_cron_and_timezone(
        cron_expression,
        timezone,
        min_interval_seconds=min_interval_seconds,
        now=now,
    )
    base_local = (now or datetime.now(UTC)).astimezone(tz)
    it = croniter(cron, base_local)
    results: list[tuple[datetime, datetime]] = []
    for _ in range(count):
        nxt_local = it.get_next(datetime)
        if nxt_local.tzinfo is None:
            nxt_local = nxt_local.replace(tzinfo=tz)
        nxt_utc = nxt_local.astimezone(UTC)
        results.append((nxt_utc, nxt_local))
    return _describe_cron(cron, timezone), results


def compute_next_run_utc(
    cron_expression: str,
    timezone: str,
    *,
    now: datetime | None = None,
) -> datetime:
    """Compute the next single future occurrence in UTC."""
    tz = ZoneInfo(timezone)
    base_local = (now or datetime.now(UTC)).astimezone(tz)
    nxt_local = croniter(cron_expression.strip(), base_local).get_next(datetime)
    if nxt_local.tzinfo is None:
        nxt_local = nxt_local.replace(tzinfo=tz)
    return nxt_local.astimezone(UTC)


def build_apscheduler_cron_trigger(cron_expression: str, timezone: str) -> CronTrigger:
    """Convert validated 5-field cron + IANA timezone into APScheduler 3.x CronTrigger."""
    tz = ZoneInfo(timezone)
    return CronTrigger.from_crontab(cron_expression.strip(), timezone=tz)
