"""Voice-to-workflow compiler orchestrating Sarvam LLM and deterministic validation."""

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.compiler.prompts import build_compiler_system_prompt
from app.compiler.schemas import (
    ClarificationQuestion,
    CompiledResult,
    CompileRequest,
    CompileResult,
    InvalidCompilationResult,
    LLMCompilerEnvelope,
    NeedsClarificationResult,
    UnsupportedResult,
    ValidationIssue,
)
from app.compiler.validator import validate_workflow_definition
from app.core.config import Settings
from app.core.exceptions import DomainValidationError
from app.integrations.sarvam.schemas import ChatMessage
from app.integrations.sarvam.text_generation import SarvamLLMClient

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _sanitize_untrusted_text(value: str) -> str:
    return _CONTROL_CHARS_RE.sub("", value).strip()


class WorkflowCompiler:
    """Compiles natural-language instructions into validated draft workflows."""

    def __init__(self, llm_client: SarvamLLMClient, settings: Settings) -> None:
        self._llm = llm_client
        self._settings = settings

    def _validate_and_normalize_request(
        self, request: CompileRequest
    ) -> tuple[str, str, dict[str, str]]:
        instruction = _sanitize_untrusted_text(request.instruction)
        if not instruction:
            raise DomainValidationError("Instruction cannot be empty.")
        if len(instruction) > self._settings.compiler_max_instruction_length:
            raise DomainValidationError(
                f"Instruction exceeds max length of "
                f"{self._settings.compiler_max_instruction_length} characters."
            )

        try:
            ZoneInfo(request.timezone)
        except ZoneInfoNotFoundError as exc:
            raise DomainValidationError(f"Invalid IANA timezone '{request.timezone}'.") from exc

        if len(request.clarifications) > self._settings.compiler_max_clarifications:
            raise DomainValidationError("Too many clarification entries provided.")

        sanitized_clarifications = {
            _sanitize_untrusted_text(k)[:64]: _sanitize_untrusted_text(v)[:500]
            for k, v in request.clarifications.items()
            if _sanitize_untrusted_text(k) and _sanitize_untrusted_text(v)
        }
        return instruction, request.timezone, sanitized_clarifications

    async def compile_workflow(
        self,
        request: CompileRequest,
        *,
        now: datetime | None = None,
    ) -> CompileResult:
        """Compile natural-language input into a validated CompileResult."""
        instruction, timezone, clarifications = self._validate_and_normalize_request(request)

        user_payload = {
            "instruction": instruction,
            "language_code": request.language_code,
            "timezone": timezone,
            "clarifications": clarifications,
        }
        messages = [
            ChatMessage(role="system", content=build_compiler_system_prompt()),
            ChatMessage(role="user", content=json.dumps(user_payload, ensure_ascii=False)),
        ]

        envelope, _llm_meta = await self._llm.generate_structured(
            messages=messages,
            response_schema=LLMCompilerEnvelope,
            temperature=0.1,
            max_tokens=self._settings.compiler_max_tokens,
        )

        if envelope.status == "unsupported":
            return UnsupportedResult(
                reason=envelope.reason
                or "The requested workflow requires unsupported capabilities.",
                unsupported_capabilities=envelope.unsupported_capabilities,
            )

        if envelope.status == "needs_clarification":
            unanswered = [q for q in envelope.questions if q.id not in clarifications][
                : self._settings.compiler_max_clarifications
            ]
            if not unanswered:
                unanswered = [
                    ClarificationQuestion(
                        id="additional_details",
                        field="instruction",
                        question=(
                            "Please provide more specific details to complete this workflow."
                        ),
                        required=True,
                    )
                ]
            return NeedsClarificationResult(
                questions=unanswered,
                partial_summary=envelope.summary,
            )

        if envelope.workflow is None:
            return InvalidCompilationResult(
                reason="Compiler returned status='compiled' without a workflow definition.",
                errors=[
                    ValidationIssue(
                        code="missing_workflow",
                        path="workflow",
                        message="No workflow definition was produced.",
                    )
                ],
            )

        # Deterministic validation with at most 1 bounded semantic correction attempt
        workflow, validation = validate_workflow_definition(
            envelope.workflow,
            settings=self._settings,
            now=now,
        )
        if validation.valid and workflow is not None:
            return CompiledResult(
                workflow=workflow,
                summary=envelope.summary or workflow.name,
                warnings=validation.warnings,
                required_integrations=validation.required_integrations,
                required_permissions=validation.required_permissions,
                schedule_preview=validation.schedule_preview,
                execution_ready=validation.execution_ready,
                topological_order=validation.topological_order,
            )

        # Bounded single semantic correction attempt
        error_summary = [err.model_dump() for err in validation.errors[:8]]
        correction_messages = [
            *messages,
            ChatMessage(
                role="assistant",
                content=envelope.model_dump_json()[:4000],
            ),
            ChatMessage(
                role="user",
                content=(
                    "The generated workflow failed deterministic validation with these errors: "
                    f"{json.dumps(error_summary)}. Fix the workflow or return "
                    "status='needs_clarification' / status='unsupported' if impossible."
                ),
            ),
        ]
        corrected_env, _ = await self._llm.generate_structured(
            messages=correction_messages,
            response_schema=LLMCompilerEnvelope,
            temperature=0.1,
            max_tokens=self._settings.compiler_max_tokens,
        )

        if corrected_env.status == "unsupported":
            return UnsupportedResult(
                reason=corrected_env.reason
                or "The requested workflow requires unsupported capabilities.",
                unsupported_capabilities=corrected_env.unsupported_capabilities,
            )
        if corrected_env.status == "needs_clarification" and corrected_env.questions:
            return NeedsClarificationResult(
                questions=corrected_env.questions[: self._settings.compiler_max_clarifications],
                partial_summary=corrected_env.summary,
            )
        if corrected_env.workflow is not None:
            workflow2, validation2 = validate_workflow_definition(
                corrected_env.workflow,
                settings=self._settings,
                now=now,
            )
            if validation2.valid and workflow2 is not None:
                return CompiledResult(
                    workflow=workflow2,
                    summary=corrected_env.summary or workflow2.name,
                    warnings=validation2.warnings,
                    required_integrations=validation2.required_integrations,
                    required_permissions=validation2.required_permissions,
                    schedule_preview=validation2.schedule_preview,
                    execution_ready=validation2.execution_ready,
                    topological_order=validation2.topological_order,
                )
            return InvalidCompilationResult(
                reason="Generated workflow failed deterministic validation.",
                errors=validation2.errors,
            )

        return InvalidCompilationResult(
            reason="Generated workflow failed deterministic validation.",
            errors=validation.errors,
        )
