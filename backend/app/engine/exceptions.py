"""Domain exceptions for the deterministic workflow execution engine."""

from typing import Any

from fastapi import status

from app.core.exceptions import AppError


class EngineError(AppError):
    """Base error for workflow execution engine failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: str = "engine_error",
        details: Any = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            error_code=error_code,
            details=details,
        )


class InvalidStateTransitionError(EngineError):
    """Raised when an invalid workflow run or step run state transition is attempted."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_409_CONFLICT,
            error_code="invalid_state_transition",
            details=details,
        )


class PreflightError(EngineError):
    """Raised when workflow preflight validation fails before execution."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_code="preflight_failed",
            details=details,
        )


class ApprovalRequiredError(EngineError):
    """Raised when a workflow version lacks valid backend approval."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="approval_required",
            details=details,
        )


class ReferenceResolutionError(EngineError):
    """Raised when a dynamic NodeOutputRef cannot be safely resolved."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_code="reference_resolution_error",
            details=details,
        )


class ConditionEvaluationError(EngineError):
    """Raised when a condition cannot be deterministically evaluated."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_code="condition_evaluation_error",
            details=details,
        )


class ExecutionTimeoutError(EngineError):
    """Raised when workflow or node execution exceeds configured bounds."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            error_code="execution_timeout",
            details=details,
        )
