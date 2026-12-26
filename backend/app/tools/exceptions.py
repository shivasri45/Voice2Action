"""Tool registry and execution exceptions."""

from typing import Any

from fastapi import status

from app.core.exceptions import AppError


class ToolError(AppError):
    """Base exception for tool registry and execution failures."""


class ToolNotFoundError(ToolError):
    """Raised when a requested tool ID is not registered."""

    def __init__(self, tool_id: str) -> None:
        super().__init__(
            f"Tool '{tool_id}' is not registered.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="tool_not_found",
            details={"tool_id": tool_id},
        )


class ToolRegistrationError(ToolError):
    """Raised when registering an invalid or duplicate tool definition."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code="tool_registration_error",
        )


class ToolPermissionDeniedError(ToolError):
    """Raised when execution context lacks required permissions or confirmation."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="tool_permission_denied",
            details=details,
        )


class ToolConfigurationError(ToolError):
    """Raised when a tool's required integration is unconfigured or unavailable."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="tool_not_configured",
            details=details,
        )


class ToolValidationError(ToolError):
    """Raised when tool input or output fails schema validation."""

    def __init__(self, message: str, details: Any = None) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="tool_validation_error",
            details=details,
        )
