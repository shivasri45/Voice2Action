"""On-demand multilingual Sarvam explanations with deterministic fallback."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.compiler.patch_schema import WorkflowSemanticDiff
from app.core.config import Settings
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.exceptions import SarvamError
from app.integrations.sarvam.schemas import ChatMessage
from app.integrations.sarvam.text_generation import SarvamLLMClient
from app.services.evidence_service import ExecutionEvidenceReport

ExplanationLanguage = Literal["en-IN", "hi-IN", "hinglish"]


class ExplainRequest(BaseModel):
    """Request payload for on-demand run or diff explanations."""

    model_config = ConfigDict(extra="forbid")

    language: ExplanationLanguage = "hinglish"


class ExplainDiffRequest(BaseModel):
    """Request payload for explaining a semantic workflow diff."""

    model_config = ConfigDict(extra="forbid")

    language: ExplanationLanguage = "hinglish"
    diff: WorkflowSemanticDiff


class ExplanationResponse(BaseModel):
    """Generated or deterministic fallback explanation."""

    model_config = ConfigDict(extra="forbid")

    language: ExplanationLanguage
    explanation: str
    source: Literal["sarvam_llm", "deterministic_fallback"]
    provider_request_id: str | None = None
    warnings: list[str] = Field(default_factory=list)


_EXPLAIN_SYSTEM_PROMPT = (
    "You are the Voice2Action Explanation Assistant. Explain the provided authoritative "
    "workflow execution evidence or semantic diff clearly in the requested language "
    "(English, Hindi, or Hinglish). "
    "Strict rules:\n"
    "- Preserve exact numbers, node names, and statuses.\n"
    "- Never claim an action succeeded if its status is 'failed', 'skipped', 'cancelled', "
    "or 'indeterminate'.\n"
    "- Never claim a simulated action was actually executed.\n"
    "- Keep the explanation concise (2-4 sentences)."
)


def _deterministic_run_fallback(
    report: ExecutionEvidenceReport, language: ExplanationLanguage
) -> str:
    if language == "hi-IN":
        return (
            f"वर्कफ़्लो '{report.workflow_name}' (v{report.workflow_version_number}) की "
            f"स्थिति '{report.status.value}' रही। "
            f"{len(report.executed_nodes)} नोड चले और {len(report.skipped_nodes)} नोड स्किप हुए।"
        )
    if language == "hinglish":
        return (
            f"Workflow '{report.workflow_name}' (v{report.workflow_version_number}) ka status "
            f"'{report.status.value}' raha. "
            f"{len(report.executed_nodes)} nodes execute hue aur "
            f"{len(report.skipped_nodes)} nodes skip hue."
        )
    return (
        f"Workflow '{report.workflow_name}' (v{report.workflow_version_number}) finished with "
        f"status '{report.status.value}'. Executed {len(report.executed_nodes)} node(s) and "
        f"skipped {len(report.skipped_nodes)} node(s)."
    )


def _deterministic_diff_fallback(
    diff: WorkflowSemanticDiff, language: ExplanationLanguage
) -> str:
    summaries = "; ".join(c.summary for c in diff.changes) or "No executable changes."
    if language == "hi-IN":
        return f"प्रस्तावित बदलाव: {summaries}"
    if language == "hinglish":
        return f"Proposed changes: {summaries}"
    return f"Proposed changes: {summaries}"


class ExplanationService:
    """Generates bounded on-demand explanations via Sarvam LLM with safe fallback."""

    def __init__(self, http_client: SarvamHttpClient, settings: Settings) -> None:
        self._llm = SarvamLLMClient(http_client, settings)
        self._settings = settings

    async def explain_run(
        self,
        report: ExecutionEvidenceReport,
        language: ExplanationLanguage,
    ) -> ExplanationResponse:
        """Explain an ExecutionEvidenceReport in Hindi, English, or Hinglish."""
        if self._settings.sarvam_api_key is None:
            return ExplanationResponse(
                language=language,
                explanation=_deterministic_run_fallback(report, language),
                source="deterministic_fallback",
                warnings=["SARVAM_API_KEY not configured; used deterministic fallback."],
            )

        payload = {
            "requested_language": language,
            "evidence": {
                "workflow_name": report.workflow_name,
                "version": report.workflow_version_number,
                "status": report.status.value,
                "executed_nodes": report.executed_nodes,
                "skipped_nodes": report.skipped_nodes,
                "indeterminate_nodes": report.indeterminate_nodes,
                "condition_decisions": report.condition_decisions,
                "provider_confirmations": report.provider_confirmations,
                "error_message": report.error_message,
            },
        }
        try:
            res = await self._llm.generate_text(
                messages=[
                    ChatMessage(role="system", content=_EXPLAIN_SYSTEM_PROMPT),
                    ChatMessage(role="user", content=json.dumps(payload, ensure_ascii=False)),
                ],
                temperature=0.2,
                max_tokens=300,
            )
            return ExplanationResponse(
                language=language,
                explanation=res.text,
                source="sarvam_llm",
                provider_request_id=res.request_id,
            )
        except SarvamError as exc:
            return ExplanationResponse(
                language=language,
                explanation=_deterministic_run_fallback(report, language),
                source="deterministic_fallback",
                warnings=[f"Sarvam explanation unavailable ({exc.error_code}); used fallback."],
            )

    async def explain_diff(
        self,
        diff: WorkflowSemanticDiff,
        language: ExplanationLanguage,
    ) -> ExplanationResponse:
        """Explain a WorkflowSemanticDiff in Hindi, English, or Hinglish."""
        if self._settings.sarvam_api_key is None:
            return ExplanationResponse(
                language=language,
                explanation=_deterministic_diff_fallback(diff, language),
                source="deterministic_fallback",
                warnings=["SARVAM_API_KEY not configured; used deterministic fallback."],
            )

        payload = {
            "requested_language": language,
            "diff": diff.model_dump(mode="json"),
        }
        try:
            res = await self._llm.generate_text(
                messages=[
                    ChatMessage(role="system", content=_EXPLAIN_SYSTEM_PROMPT),
                    ChatMessage(role="user", content=json.dumps(payload, ensure_ascii=False)),
                ],
                temperature=0.2,
                max_tokens=300,
            )
            return ExplanationResponse(
                language=language,
                explanation=res.text,
                source="sarvam_llm",
                provider_request_id=res.request_id,
            )
        except SarvamError as exc:
            return ExplanationResponse(
                language=language,
                explanation=_deterministic_diff_fallback(diff, language),
                source="deterministic_fallback",
                warnings=[f"Sarvam explanation unavailable ({exc.error_code}); used fallback."],
            )
