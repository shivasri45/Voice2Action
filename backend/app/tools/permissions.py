"""Lightweight permission checks and short-lived single-use confirmations."""

import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any

from app.core.logging import get_logger
from app.tools.context import ToolExecutionContext
from app.tools.exceptions import ToolPermissionDeniedError

logger = get_logger(__name__)


@dataclass
class _ConfirmationRecord:
    tool_id: str
    destination: str
    payload_hash: str
    expires_at: float


class ConfirmationManager:
    """In-memory single-use, payload-bound confirmation token store."""

    def __init__(self, ttl_seconds: float = 180.0) -> None:
        self._ttl_seconds = ttl_seconds
        self._tokens: dict[str, _ConfirmationRecord] = {}

    @staticmethod
    def _hash_payload(tool_id: str, destination: str, params: dict[str, Any]) -> str:
        canonical = json.dumps(
            {"tool_id": tool_id, "destination": destination, "params": params},
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def issue(
        self,
        *,
        tool_id: str,
        destination: str,
        params: dict[str, Any],
    ) -> tuple[str, float]:
        """Issue a short-lived confirmation token bound to exact tool/destination/params."""
        now = time.monotonic()
        self._prune_expired(now)
        token = secrets.token_urlsafe(24)
        expires_at = now + self._ttl_seconds
        self._tokens[token] = _ConfirmationRecord(
            tool_id=tool_id,
            destination=destination,
            payload_hash=self._hash_payload(tool_id, destination, params),
            expires_at=expires_at,
        )
        return token, self._ttl_seconds

    def consume(
        self,
        *,
        token: str | None,
        tool_id: str,
        destination: str,
        params: dict[str, Any],
    ) -> None:
        """Validate and consume a single-use confirmation token."""
        if not token:
            raise ToolPermissionDeniedError(
                f"Tool '{tool_id}' requires explicit confirmation before execution."
            )
        now = time.monotonic()
        self._prune_expired(now)
        record = self._tokens.pop(token, None)
        if record is None:
            raise ToolPermissionDeniedError(
                "Confirmation token is missing, expired, or already used."
            )
        expected_hash = self._hash_payload(tool_id, destination, params)
        if (
            record.tool_id != tool_id
            or record.destination != destination
            or record.payload_hash != expected_hash
        ):
            raise ToolPermissionDeniedError(
                "Confirmation token does not match the requested destination or payload."
            )

    def _prune_expired(self, now: float) -> None:
        expired = [k for k, v in self._tokens.items() if v.expires_at <= now]
        for k in expired:
            del self._tokens[k]


def check_tool_permissions(
    *,
    tool_id: str,
    required_permissions: list[str],
    context: ToolExecutionContext,
) -> None:
    """Verify that backend-constructed context authorizes all required capabilities."""
    missing = [
        perm for perm in required_permissions if perm not in context.authorized_capabilities
    ]
    if missing:
        logger.warning(
            "Tool permission denied",
            extra={
                "extra_data": {
                    "tool_id": tool_id,
                    "missing_permissions": missing,
                    "execution_mode": context.execution_mode,
                }
            },
        )
        raise ToolPermissionDeniedError(
            f"Missing required permissions for '{tool_id}': {missing}",
            details={"missing_permissions": missing},
        )
