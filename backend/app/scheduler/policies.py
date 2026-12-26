"""Scheduling overlap, missed-execution, and active-run policies."""

from enum import StrEnum

from app.models.workflow import WorkflowRunStatus


class OverlapPolicy(StrEnum):
    """Policy when a scheduled occurrence arrives while a run is already active."""

    SKIP_IF_RUNNING = "skip_if_running"


class MissedPolicy(StrEnum):
    """Policy when scheduled occurrences are missed during downtime."""

    SKIP_MISSED_OCCURRENCES = "skip_missed_occurrences"


ACTIVE_RUN_STATUSES: tuple[str, ...] = (
    WorkflowRunStatus.PENDING.value,
    WorkflowRunStatus.RUNNING.value,
)
