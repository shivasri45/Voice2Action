"""Sarvam LLM text and structured-output generation adapter."""

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.exceptions import DomainValidationError
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.exceptions import SarvamResponseValidationError
from app.integrations.sarvam.schemas import (
    ChatMessage,
    SarvamChatCompletionResponse,
    SarvamTextGenerationResult,
)

SchemaT = TypeVar("SchemaT", bound=BaseModel)

_CODE_FENCE_PATTERN = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def _strip_code_fences(raw_text: str) -> str:
    stripped = raw_text.strip()
    match = _CODE_FENCE_PATTERN.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _prepare_strict_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Ensure top-level and nested object schemas disallow additionalProperties."""
    cleaned = dict(schema)
    if cleaned.get("type") == "object":
        cleaned.setdefault("additionalProperties", False)
        props = cleaned.get("properties")
        if isinstance(props, dict):
            cleaned["properties"] = {
                k: _prepare_strict_json_schema(v) if isinstance(v, dict) else v
                for k, v in props.items()
            }
    if "$defs" in cleaned and isinstance(cleaned["$defs"], dict):
        cleaned["$defs"] = {
            k: _prepare_strict_json_schema(v) if isinstance(v, dict) else v
            for k, v in cleaned["$defs"].items()
        }
    return cleaned


class SarvamLLMClient:
    """Adapter for Sarvam V2 Chat Completions API."""

    def __init__(self, http_client: SarvamHttpClient, settings: Settings) -> None:
        self._http = http_client
        self._settings = settings

    @staticmethod
    def _validate_messages(messages: list[ChatMessage]) -> list[dict[str, str]]:
        if not messages:
            raise DomainValidationError("At least one chat message is required.")
        if len(messages) > 20:
            raise DomainValidationError("Too many chat messages in a single request.")
        return [{"role": msg.role, "content": msg.content} for msg in messages]

    @staticmethod
    def _extract_choice_text(parsed: SarvamChatCompletionResponse) -> str:
        if not parsed.choices:
            raise SarvamResponseValidationError("Sarvam LLM returned no choices.")
        message = parsed.choices[0].get("message")
        if not isinstance(message, dict):
            raise SarvamResponseValidationError("Sarvam LLM choice is missing 'message'.")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise SarvamResponseValidationError("Sarvam LLM returned empty content.")
        return content.strip()

    @staticmethod
    def _extract_usage(raw_usage: dict[str, Any] | None) -> dict[str, int] | None:
        if not isinstance(raw_usage, dict):
            return None
        usage: dict[str, int] = {}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            val = raw_usage.get(key)
            if isinstance(val, int):
                usage[key] = val
        return usage or None

    async def generate_text(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> SarvamTextGenerationResult:
        """Generate text from Sarvam LLM chat completions."""
        if temperature is not None and not (0.0 <= temperature <= 1.5):
            raise DomainValidationError("Temperature must be between 0.0 and 1.5.")
        if max_tokens is not None and not (1 <= max_tokens <= 4096):
            raise DomainValidationError("max_tokens must be between 1 and 4096.")

        payload_body: dict[str, Any] = {
            "model": self._settings.sarvam_llm_model,
            "messages": self._validate_messages(messages),
        }
        if temperature is not None:
            payload_body["temperature"] = temperature
        if max_tokens is not None:
            payload_body["max_tokens"] = max_tokens
        if response_format is not None:
            payload_body["response_format"] = response_format

        raw = await self._http.request_json(
            operation="llm_chat_completion",
            model=self._settings.sarvam_llm_model,
            method="POST",
            path="/v2/chat/completions",
            allow_retry=False,
            json_body=payload_body,
        )

        parsed = SarvamChatCompletionResponse.model_validate(raw)
        text = self._extract_choice_text(parsed)
        return SarvamTextGenerationResult(
            text=text,
            model=parsed.model or self._settings.sarvam_llm_model,
            request_id=parsed.id,
            usage=self._extract_usage(parsed.usage),
        )

    async def generate_structured(
        self,
        messages: list[ChatMessage],
        response_schema: type[SchemaT],
        *,
        temperature: float = 0.1,
        max_tokens: int = 1024,
    ) -> tuple[SchemaT, SarvamTextGenerationResult]:
        """Generate and validate structured JSON output with at most 1 correction attempt."""
        strict_schema = _prepare_strict_json_schema(response_schema.model_json_schema())
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": response_schema.__name__,
                "strict": True,
                "schema": strict_schema,
            },
        }

        current_messages = list(messages)
        last_error: str = "Unknown validation error"

        for attempt in range(2):
            result = await self.generate_text(
                current_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format,
            )
            cleaned = _strip_code_fences(result.text)
            try:
                validated = response_schema.model_validate_json(cleaned)
                return validated, result
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                last_error = str(exc)
                if attempt == 0:
                    current_messages = [
                        *messages,
                        ChatMessage(role="assistant", content=result.text[:4000]),
                        ChatMessage(
                            role="user",
                            content=(
                                "Your previous response did not match the JSON schema. "
                                f"Validation error: {last_error[:400]}. "
                                "Return ONLY a valid JSON object matching the schema."
                            ),
                        ),
                    ]
                    continue

        raise SarvamResponseValidationError(
            "Sarvam LLM failed to produce valid structured JSON.",
            details={"validation_error": last_error[:300]},
        )
