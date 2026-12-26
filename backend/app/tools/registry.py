"""Central tool registry handling registration, lookup, validation, and invocation."""

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.logging import get_logger
from app.tools.context import ToolExecutionContext
from app.tools.definitions import ToolDefinition
from app.tools.exceptions import (
    ToolConfigurationError,
    ToolNotFoundError,
    ToolRegistrationError,
    ToolValidationError,
)
from app.tools.permissions import ConfirmationManager, check_tool_permissions
from app.tools.schemas import (
    ToolResult,
    ToolResultError,
    ToolResultMetadata,
    ToolStatus,
)

logger = get_logger(__name__)

_TOOL_ID_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class HandlerExecutionOutcome:
    """Internal return value from a tool handler."""

    status: str  # "succeeded" | "failed" | "indeterminate"
    output: dict[str, Any] | None = None
    attempt: int = 1
    provider_request_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None


ToolHandler = Callable[
    [BaseModel, ToolExecutionContext],
    Awaitable[HandlerExecutionOutcome],
]


class ToolRegistry:
    """Single authoritative registry for tool definitions and runtime handlers."""

    def __init__(self, confirmation_manager: ConfirmationManager | None = None) -> None:
        self._definitions: dict[str, ToolDefinition] = {}
        self._handlers: dict[str, ToolHandler] = {}
        self.confirmations = confirmation_manager or ConfirmationManager()

    def register(
        self,
        definition: ToolDefinition,
        handler: ToolHandler | None = None,
    ) -> None:
        """Register a trusted tool definition and optional runtime handler."""
        if not _TOOL_ID_RE.match(definition.id):
            raise ToolRegistrationError(f"Invalid tool identifier '{definition.id}'.")
        if definition.id in self._definitions:
            raise ToolRegistrationError(f"Duplicate tool registration for '{definition.id}'.")
        self._definitions[definition.id] = definition
        if handler is not None:
            self._handlers[definition.id] = handler

    def get_definition(self, tool_id: str) -> ToolDefinition | None:
        """Return ToolDefinition by ID or None."""
        return self._definitions.get(tool_id)

    def list_definitions(self) -> list[ToolDefinition]:
        """Return all registered ToolDefinitions in deterministic order."""
        return [self._definitions[k] for k in sorted(self._definitions.keys())]

    def has_handler(self, tool_id: str) -> bool:
        """Return True if a runtime handler is attached for tool_id."""
        return tool_id in self._handlers

    def resolve_status(
        self,
        tool_id: str,
        *,
        settings: Settings,
        verified_integrations: dict[str, bool] | None = None,
    ) -> ToolStatus:
        """Compute current capability status without making network calls."""
        definition = self._definitions.get(tool_id)
        if definition is None:
            return ToolStatus.UNAVAILABLE
        if tool_id not in self._handlers:
            return ToolStatus.PLANNED

        missing_cfg = self._missing_config(definition, settings)
        if missing_cfg:
            return ToolStatus.IMPLEMENTED_UNCONFIGURED

        if not definition.required_config:
            return ToolStatus.AVAILABLE

        if verified_integrations is not None:
            is_verified = verified_integrations.get(definition.integration)
            if is_verified is True:
                return ToolStatus.AVAILABLE
            if is_verified is False:
                return ToolStatus.UNAVAILABLE

        return ToolStatus.CONFIGURED_UNVERIFIED

    @staticmethod
    def _missing_config(definition: ToolDefinition, settings: Settings) -> list[str]:
        checks: dict[str, bool] = {
            "GITHUB_TOKEN": settings.github_token is None,
            "TELEGRAM_BOT_TOKEN": settings.telegram_bot_token is None,
            "TELEGRAM_ALLOWED_CHAT_ID": not settings.telegram_allowed_chat_id,
            "SARVAM_API_KEY": settings.sarvam_api_key is None,
        }
        return [key for key in definition.required_config if checks.get(key, False)]

    async def invoke(
        self,
        *,
        tool_id: str,
        params: dict[str, Any],
        context: ToolExecutionContext,
        settings: Settings,
        verified_integrations: dict[str, bool] | None = None,
    ) -> ToolResult:
        """Validate inputs, check permissions/config, execute handler, validate output."""
        definition = self._definitions.get(tool_id)
        if definition is None:
            raise ToolNotFoundError(tool_id)

        handler = self._handlers.get(tool_id)
        if handler is None:
            raise ToolConfigurationError(
                f"Tool '{tool_id}' is planned and has no runtime handler."
            )

        # 1. Input schema validation
        try:
            validated_input = definition.input_model.model_validate(params)
        except ValidationError as exc:
            raise ToolValidationError(
                f"Invalid input parameters for '{tool_id}'.",
                details=exc.errors(),
            ) from exc

        # 2. Permission check
        check_tool_permissions(
            tool_id=tool_id,
            required_permissions=definition.required_permissions,
            context=context,
        )

        # 3. Configuration check
        missing_cfg = self._missing_config(definition, settings)
        if missing_cfg:
            raise ToolConfigurationError(
                f"Integration '{definition.integration}' is not configured.",
                details={"missing_config": missing_cfg},
            )

        if (
            verified_integrations is not None
            and verified_integrations.get(definition.integration) is False
        ):
            raise ToolConfigurationError(
                f"Integration '{definition.integration}' failed verification."
            )

        # 4. Explicit confirmation check for external side-effect tools
        if definition.requires_confirmation:
            destination = (
                context.approved_destinations.get(definition.integration)
                or settings.telegram_allowed_chat_id
                or ""
            )
            self.confirmations.consume(
                token=context.confirmation_token,
                tool_id=tool_id,
                destination=destination,
                params=validated_input.model_dump(mode="json", exclude_none=True),
            )

        start = time.perf_counter()
        timeout_sec = float(definition.default_timeout_seconds)

        try:
            outcome = await asyncio.wait_for(
                handler(validated_input, context),
                timeout=timeout_sec,
            )
        except TimeoutError:
            duration_ms = (time.perf_counter() - start) * 1000
            status_str = (
                "indeterminate"
                if definition.side_effect.value == "external_write"
                else "failed"
            )
            return ToolResult(
                invocation_id=context.invocation_id,
                tool_id=tool_id,
                status=status_str,
                output=None,
                metadata=ToolResultMetadata(
                    duration_ms=round(duration_ms, 2),
                    provider=definition.integration,
                    attempt=1,
                ),
                error=ToolResultError(
                    code="tool_timeout",
                    message=(
                        f"Tool '{tool_id}' timed out after {timeout_sec:.0f}s."
                        + (
                            " External delivery status is uncertain."
                            if status_str == "indeterminate"
                            else ""
                        )
                    ),
                ),
            )

        duration_ms = (time.perf_counter() - start) * 1000
        meta = ToolResultMetadata(
            duration_ms=round(duration_ms, 2),
            provider=definition.integration,
            attempt=outcome.attempt,
            provider_request_id=outcome.provider_request_id,
        )

        if outcome.status != "succeeded":
            return ToolResult(
                invocation_id=context.invocation_id,
                tool_id=tool_id,
                status="indeterminate" if outcome.status == "indeterminate" else "failed",
                output=None,
                metadata=meta,
                error=ToolResultError(
                    code=outcome.error_code or "tool_execution_failed",
                    message=outcome.error_message or f"Tool '{tool_id}' failed.",
                ),
            )

        # 5. Output schema validation & bounded output size
        try:
            validated_output = definition.output_model.model_validate(outcome.output or {})
        except ValidationError:
            return ToolResult(
                invocation_id=context.invocation_id,
                tool_id=tool_id,
                status="failed",
                output=None,
                metadata=meta,
                error=ToolResultError(
                    code="invalid_tool_output",
                    message="Tool handler produced output failing schema validation.",
                ),
            )

        output_dict = validated_output.model_dump(mode="json")
        encoded_size = len(json.dumps(output_dict).encode("utf-8"))
        if encoded_size > settings.max_tool_output_bytes:
            return ToolResult(
                invocation_id=context.invocation_id,
                tool_id=tool_id,
                status="failed",
                output=None,
                metadata=meta,
                error=ToolResultError(
                    code="tool_output_too_large",
                    message=(
                        f"Tool output ({encoded_size} bytes) exceeds limit "
                        f"({settings.max_tool_output_bytes} bytes)."
                    ),
                ),
            )

        return ToolResult(
            invocation_id=context.invocation_id,
            tool_id=tool_id,
            status="succeeded",
            output=output_dict,
            metadata=meta,
            error=None,
        )
