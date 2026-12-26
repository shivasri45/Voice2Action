"""Reusable async HTTP client for Sarvam AI with bounded retries and observability."""

import asyncio
import random
import time
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import DomainValidationError
from app.core.logging import get_logger
from app.integrations.sarvam.exceptions import (
    SarvamAuthenticationError,
    SarvamConfigurationError,
    SarvamProviderError,
    SarvamRateLimitError,
    SarvamTimeoutError,
)

logger = get_logger(__name__)

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_MAX_RETRY_AFTER_SECONDS = 10.0


class SarvamHttpClient:
    """Async HTTP client managing connection pooling, auth headers, and retries."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        timeout = httpx.Timeout(
            connect=min(10.0, settings.sarvam_timeout_seconds),
            read=settings.sarvam_timeout_seconds,
            write=settings.sarvam_timeout_seconds,
            pool=5.0,
        )
        self._client = httpx.AsyncClient(
            base_url=settings.sarvam_base_url,
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        """Close underlying HTTP connection pool."""
        await self._client.aclose()

    def _require_api_key(self) -> str:
        if self._settings.sarvam_api_key is None:
            raise SarvamConfigurationError()
        key = self._settings.sarvam_api_key.get_secret_value().strip()
        if not key:
            raise SarvamConfigurationError()
        return key

    @staticmethod
    def _parse_retry_after(response: httpx.Response) -> float | None:
        header = response.headers.get("Retry-After")
        if not header:
            return None
        try:
            seconds = float(header)
        except ValueError:
            return None
        if seconds < 0:
            return None
        return min(seconds, _MAX_RETRY_AFTER_SECONDS)

    @staticmethod
    def _backoff_delay(attempt: int, retry_after: float | None = None) -> float:
        if retry_after is not None:
            return retry_after
        base = 0.5 * (2**attempt)
        jitter = random.uniform(0.0, 0.25)
        return min(base + jitter, _MAX_RETRY_AFTER_SECONDS)

    @staticmethod
    def _extract_request_id(response: httpx.Response) -> str | None:
        header_id = response.headers.get("x-request-id") or response.headers.get("request-id")
        if header_id:
            return header_id
        try:
            payload = response.json()
            if isinstance(payload, dict) and isinstance(payload.get("request_id"), str):
                return payload["request_id"]
        except Exception:
            pass
        return None

    async def request_json(
        self,
        *,
        operation: str,
        model: str,
        method: str,
        path: str,
        allow_retry: bool = True,
        json_body: dict[str, Any] | None = None,
        form_data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an authenticated Sarvam API request and return parsed JSON."""
        api_key = self._require_api_key()
        max_attempts = (self._settings.sarvam_max_retries + 1) if allow_retry else 1
        start = time.perf_counter()
        last_error: Exception | None = None

        for attempt in range(max_attempts):
            try:
                response = await self._client.request(
                    method=method,
                    url=path,
                    headers={"api-subscription-key": api_key},
                    json=json_body,
                    data=form_data,
                    files=files,
                )
            except httpx.TimeoutException as exc:
                last_error = SarvamTimeoutError()
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(self._backoff_delay(attempt))
                    continue
                self._log_call(
                    operation=operation,
                    model=model,
                    duration_ms=(time.perf_counter() - start) * 1000,
                    retries=attempt,
                    success=False,
                    error_category="timeout",
                )
                raise last_error from exc
            except httpx.HTTPError as exc:
                last_error = SarvamProviderError("Unable to connect to Sarvam AI service.")
                if attempt + 1 < max_attempts:
                    await asyncio.sleep(self._backoff_delay(attempt))
                    continue
                self._log_call(
                    operation=operation,
                    model=model,
                    duration_ms=(time.perf_counter() - start) * 1000,
                    retries=attempt,
                    success=False,
                    error_category="network_error",
                )
                raise last_error from exc

            provider_request_id = self._extract_request_id(response)

            if response.status_code in (401, 403):
                self._log_call(
                    operation=operation,
                    model=model,
                    duration_ms=(time.perf_counter() - start) * 1000,
                    retries=attempt,
                    success=False,
                    error_category="authentication_error",
                    provider_request_id=provider_request_id,
                )
                raise SarvamAuthenticationError()

            if response.status_code in (400, 422):
                self._log_call(
                    operation=operation,
                    model=model,
                    duration_ms=(time.perf_counter() - start) * 1000,
                    retries=attempt,
                    success=False,
                    error_category="invalid_request",
                    provider_request_id=provider_request_id,
                )
                raise DomainValidationError("Sarvam AI rejected the request parameters.")

            if response.status_code in _RETRYABLE_STATUS_CODES:
                is_rate_limit = response.status_code == 429
                last_error = (
                    SarvamRateLimitError()
                    if is_rate_limit
                    else SarvamProviderError(
                        f"Sarvam AI service returned status {response.status_code}."
                    )
                )
                if attempt + 1 < max_attempts:
                    retry_after = self._parse_retry_after(response)
                    await asyncio.sleep(self._backoff_delay(attempt, retry_after))
                    continue
                self._log_call(
                    operation=operation,
                    model=model,
                    duration_ms=(time.perf_counter() - start) * 1000,
                    retries=attempt,
                    success=False,
                    error_category="rate_limit" if is_rate_limit else "provider_5xx",
                    provider_request_id=provider_request_id,
                )
                raise last_error

            if response.status_code >= 400:
                self._log_call(
                    operation=operation,
                    model=model,
                    duration_ms=(time.perf_counter() - start) * 1000,
                    retries=attempt,
                    success=False,
                    error_category=f"http_{response.status_code}",
                    provider_request_id=provider_request_id,
                )
                raise SarvamProviderError(
                    f"Sarvam AI returned unexpected status {response.status_code}."
                )

            try:
                parsed = response.json()
            except ValueError as exc:
                self._log_call(
                    operation=operation,
                    model=model,
                    duration_ms=(time.perf_counter() - start) * 1000,
                    retries=attempt,
                    success=False,
                    error_category="invalid_json_response",
                    provider_request_id=provider_request_id,
                )
                raise SarvamProviderError("Sarvam AI returned a non-JSON response.") from exc

            if not isinstance(parsed, dict):
                raise SarvamProviderError("Sarvam AI returned an unexpected payload.")

            self._log_call(
                operation=operation,
                model=model,
                duration_ms=(time.perf_counter() - start) * 1000,
                retries=attempt,
                success=True,
                provider_request_id=provider_request_id,
            )
            return parsed

        raise last_error or SarvamProviderError()

    @staticmethod
    def _log_call(
        *,
        operation: str,
        model: str,
        duration_ms: float,
        retries: int,
        success: bool,
        error_category: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        context: dict[str, Any] = {
            "operation": operation,
            "model": model,
            "duration_ms": round(duration_ms, 2),
            "retry_count": retries,
            "success": success,
        }
        if error_category:
            context["error_category"] = error_category
        if provider_request_id:
            context["provider_request_id"] = provider_request_id

        if success:
            logger.info("Sarvam AI request completed", extra={"extra_data": context})
        else:
            logger.warning("Sarvam AI request failed", extra={"extra_data": context})
