"""Explicit state machines for WorkflowRun and StepRun transitions."""

from app.engine.exceptions import InvalidStateTransitionError
from app.models.workflow import StepRunStatus, WorkflowRunStatus

TERMINAL_RUN_STATUSES: frozenset[WorkflowRunStatus] = frozenset(
    {
        WorkflowRunStatus.SUCCEEDED,
        WorkflowRunStatus.FAILED,
        WorkflowRunStatus.CANCELLED,
        WorkflowRunStatus.INDETERMINATE,
        WorkflowRunStatus.INTERRUPTED,
    }
)

TERMINAL_STEP_STATUSES: frozenset[StepRunStatus] = frozenset(
    {
        StepRunStatus.SUCCEEDED,
        StepRunStatus.FAILED,
        StepRunStatus.SKIPPED,
        StepRunStatus.CANCELLED,
        StepRunStatus.INDETERMINATE,
        StepRunStatus.INTERRUPTED,
    }
)

ALLOWED_RUN_TRANSITIONS: dict[WorkflowRunStatus, frozenset[WorkflowRunStatus]] = {
    WorkflowRunStatus.PENDING: frozenset(
        {
            WorkflowRunStatus.RUNNING,
            WorkflowRunStatus.FAILED,
            WorkflowRunStatus.CANCELLED,
            WorkflowRunStatus.INTERRUPTED,
        }
    ),
    WorkflowRunStatus.RUNNING: frozenset(
        {
            WorkflowRunStatus.SUCCEEDED,
            WorkflowRunStatus.FAILED,
            WorkflowRunStatus.CANCELLED,
            WorkflowRunStatus.INDETERMINATE,
            WorkflowRunStatus.INTERRUPTED,
        }
    ),
    WorkflowRunStatus.SUCCEEDED: frozenset(),
    WorkflowRunStatus.FAILED: frozenset(),
    WorkflowRunStatus.CANCELLED: frozenset(),
    WorkflowRunStatus.INDETERMINATE: frozenset(),
    WorkflowRunStatus.INTERRUPTED: frozenset(),
}

ALLOWED_STEP_TRANSITIONS: dict[StepRunStatus, frozenset[StepRunStatus]] = {
    StepRunStatus.PENDING: frozenset(
        {
            StepRunStatus.RUNNING,
            StepRunStatus.SKIPPED,
            StepRunStatus.CANCELLED,
            StepRunStatus.FAILED,
            StepRunStatus.INTERRUPTED,
        }
    ),
    StepRunStatus.RUNNING: frozenset(
        {
            StepRunStatus.SUCCEEDED,
            StepRunStatus.FAILED,
            StepRunStatus.CANCELLED,
            StepRunStatus.INDETERMINATE,
            StepRunStatus.INTERRUPTED,
        }
    ),
    StepRunStatus.SUCCEEDED: frozenset(),
    StepRunStatus.FAILED: frozenset(),
    StepRunStatus.SKIPPED: frozenset(),
    StepRunStatus.CANCELLED: frozenset(),
    StepRunStatus.INDETERMINATE: frozenset(),
    StepRunStatus.INTERRUPTED: frozenset(),
}


def validate_run_transition(
    current: WorkflowRunStatus,
    target: WorkflowRunStatus,
) -> WorkflowRunStatus:
    """Validate and return target status or raise InvalidStateTransitionError."""
    if target not in ALLOWED_RUN_TRANSITIONS.get(current, frozenset()):
        raise InvalidStateTransitionError(
            f"Invalid workflow run transition: '{current.value}' -> '{target.value}'."
        )
    return target


def validate_step_transition(
    current: StepRunStatus,
    target: StepRunStatus,
) -> StepRunStatus:
    """Validate and return target step status or raise InvalidStateTransitionError."""
    if target not in ALLOWED_STEP_TRANSITIONS.get(current, frozenset()):
        raise InvalidStateTransitionError(
            f"Invalid step run transition: '{current.value}' -> '{target.value}'."
        )
    return target
