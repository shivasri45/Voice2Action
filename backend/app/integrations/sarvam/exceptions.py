"""Provider-specific exceptions for Sarvam AI integrations."""

from typing import Any

from fastapi import status

from app.core.exceptions import AppError


class SarvamError(AppError):
    """Base exception for Sarvam AI provider failures."""


class SarvamConfigurationError(SarvamError):
    """Raised when Sarvam AI credentials or required settings are missing."""

    def __init__(
        self,
        message: str = "Sarvam AI service is not configured on the server.",
        details: Any = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="sarvam_not_configured",
            details=details,
        )


class SarvamAuthenticationError(SarvamError):
    """Raised when Sarvam AI rejects the configured API credentials."""

    def __init__(
        self,
        message: str = "Sarvam AI authentication failed. Check server credentials.",
        details: Any = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code="sarvam_authentication_failed",
            details=details,
        )


class SarvamRateLimitError(SarvamError):
    """Raised when Sarvam AI rate limits requests."""

    def __init__(
        self,
        message: str = "Sarvam AI rate limit exceeded. Please retry shortly.",
        details: Any = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code="sarvam_rate_limited",
            details=details,
        )


class SarvamTimeoutError(SarvamError):
    """Raised when a Sarvam AI request times out."""

    def __init__(
        self,
        message: str = "Sarvam AI request timed out.",
        details: Any = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            error_code="sarvam_timeout",
            details=details,
        )


class SarvamProviderError(SarvamError):
    """Raised when Sarvam AI returns an unexpected provider or network error."""

    def __init__(
        self,
        message: str = "Sarvam AI provider request failed.",
        details: Any = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code="sarvam_provider_error",
            details=details,
        )


class SarvamResponseValidationError(SarvamError):
    """Raised when Sarvam AI returns malformed or schema-invalid output."""

    def __init__(
        self,
        message: str = "Sarvam AI returned an invalid or malformed response.",
        details: Any = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code="sarvam_invalid_response",
            details=details,
        )
