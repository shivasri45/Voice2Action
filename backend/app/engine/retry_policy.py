"""Bounded node-level retry and backoff policy."""

import random

from app.tools.definitions import ToolDefinition
from app.tools.schemas import ToolSideEffect

_NON_RETRYABLE_ERROR_CODES = frozenset(
    {
        "tool_not_found",
        "tool_validation_error",
        "tool_permission_denied",
        "tool_not_configured",
        "tool_output_validation_error",
        "tool_output_too_large",
        "github_auth_error",
        "github_forbidden",
        "github_not_found",
        "telegram_auth_error",
        "telegram_bad_request",
        "telegram_forbidden",
        "invalid_timezone",
    }
)


def should_retry_step(
    *,
    definition: ToolDefinition,
    attempt: int,
    max_attempts: int,
    result_status: str,
    error_code: str | None,
    remaining_workflow_seconds: float,
    cancelled: bool,
) -> bool:
    """Return True if a failed step attempt is eligible for bounded retry."""
    if cancelled or remaining_workflow_seconds <= 0.1:
        return False
    if attempt >= max_attempts:
        return False
    if result_status == "indeterminate":
        return False
    if definition.side_effect == ToolSideEffect.EXTERNAL_WRITE:
        return False
    if definition.retry_policy.max_attempts <= 1:
        return False
    if error_code in _NON_RETRYABLE_ERROR_CODES:
        return False
    return result_status == "failed"


def compute_backoff_seconds(base_seconds: float, attempt: int) -> float:
    """Compute bounded exponential backoff with small jitter."""
    if base_seconds <= 0.0:
        return 0.0
    delay = min(10.0, base_seconds * (2 ** max(0, attempt - 1)))
    jitter = random.uniform(0.0, min(0.25, delay * 0.25))
    return delay + jitter
