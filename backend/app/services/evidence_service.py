"""Evidence-backed execution reports and downloadable sanitized receipts."""

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.engine.executor import _sanitize_metadata
from app.models.workflow import (
    StepRun,
    StepRunStatus,
    WorkflowRun,
    WorkflowRunStatus,
    WorkflowVersion,
)
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSideEffect

EvidenceClassification = Literal[
    "application_observed",
    "provider_confirmed",
    "derived_condition_result",
    "indeterminate",
]


class NodeEvidenceEntry(BaseModel):
    """Sanitized evidence record for a single node execution attempt."""

    model_config = ConfigDict(extra="forbid")

    node_id: str
    tool_id: str | None = None
    attempt_number: int
    status: StepRunStatus
    evidence_type: EvidenceClassification
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    provider_request_id: str | None = None
    confirmed_by_provider: bool | None = None
    summary: str
    sanitized_output: dict[str, Any] | None = None
    error_category: str | None = None
    error_message: str | None = None


class ExecutionEvidenceReport(BaseModel):
    """Authoritative execution evidence derived strictly from persisted run records."""

    model_config = ConfigDict(extra="forbid")

    run_id: uuid.UUID
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    workflow_version_number: int
    workflow_name: str
    trigger_source: str
    scheduled_for: datetime | None = None
    status: WorkflowRunStatus
    is_complete: bool
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    executed_nodes: list[str] = Field(default_factory=list)
    skipped_nodes: list[str] = Field(default_factory=list)
    indeterminate_nodes: list[str] = Field(default_factory=list)
    condition_decisions: dict[str, bool] = Field(default_factory=dict)
    provider_confirmations: list[dict[str, Any]] = Field(default_factory=list)
    node_evidence: list[NodeEvidenceEntry] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ExecutionReceipt(BaseModel):
    """Downloadable sanitized execution receipt with canonical SHA-256 checksum."""

    model_config = ConfigDict(extra="forbid")

    receipt_version: Literal["1.0"] = "1.0"
    report: ExecutionEvidenceReport
    checksum_algorithm: Literal["sha256"] = "sha256"
    checksum_scope: str = "canonical_json(report)"
    checksum_note: str = (
        "Integrity checksum over persisted application records; not a cryptographic "
        "proof or independent external attestation."
    )
    checksum: str


def compute_receipt_checksum(report: ExecutionEvidenceReport) -> str:
    """Compute deterministic SHA-256 checksum over canonical JSON of report."""
    canonical = json.dumps(
        report.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_receipt_checksum(receipt: ExecutionReceipt) -> bool:
    """Verify that receipt.checksum matches canonical SHA-256 of receipt.report."""
    return receipt.checksum == compute_receipt_checksum(receipt.report)


def render_receipt_markdown(receipt: ExecutionReceipt) -> str:
    """Render a human-readable Markdown execution receipt in memory."""
    r = receipt.report
    lines = [
        f"# Execution Receipt — {r.workflow_name}",
        "",
        f"- **Run ID**: `{r.run_id}`",
        f"- **Workflow ID**: `{r.workflow_id}`",
        f"- **Version**: `v{r.workflow_version_number}` (`{r.workflow_version_id}`)",
        f"- **Trigger**: `{r.trigger_source}`",
        f"- **Status**: `{r.status.value}` (Complete: `{r.is_complete}`)",
        f"- **Started**: `{r.started_at.isoformat() if r.started_at else '—'}`",
        f"- **Completed**: `{r.completed_at.isoformat() if r.completed_at else '—'}`",
        f"- **Checksum (SHA-256)**: `{receipt.checksum}`",
        "",
        "## Node Evidence",
        "",
    ]
    for item in r.node_evidence:
        lines.append(
            f"- **{item.node_id}** (`{item.tool_id or 'condition'}`, "
            f"attempt #{item.attempt_number}) "
            f"— `{item.status.value}` [{item.evidence_type}]: {item.summary}"
        )
    if r.notes:
        lines.extend(["", "## Notes", ""])
        for note in r.notes:
            lines.append(f"- {note}")
    return "\n".join(lines)


class EvidenceService:
    """Builds sanitized ExecutionEvidenceReport and ExecutionReceipt from DB records."""

    def __init__(self, db: Session, *, registry: ToolRegistry) -> None:
        self.db = db
        self.registry = registry

    def build_evidence_report(self, run_id: uuid.UUID) -> ExecutionEvidenceReport:
        run = self.db.get(WorkflowRun, run_id)
        if run is None:
            raise NotFoundError(f"Workflow run '{run_id}' not found.")

        version = self.db.get(WorkflowVersion, run.workflow_version_id)
        version_number = version.version_number if version is not None else 1
        workflow_name = (
            str(version.definition.get("name", "Workflow"))
            if version is not None
            else "Workflow"
        )

        steps = list(
            self.db.scalars(
                select(StepRun)
                .where(StepRun.workflow_run_id == run_id)
                .order_by(StepRun.created_at.asc(), StepRun.attempt_number.asc())
            ).all()
        )

        executed_nodes: list[str] = []
        skipped_nodes: list[str] = []
        indeterminate_nodes: list[str] = []
        condition_decisions: dict[str, bool] = {}
        provider_confirmations: list[dict[str, Any]] = []
        node_evidence: list[NodeEvidenceEntry] = []

        for step in steps:
            s_status = StepRunStatus(step.status)
            sanitized_out = (
                _sanitize_metadata(step.output_metadata)
                if step.output_metadata is not None
                else None
            )
            defn = self.registry.get_definition(step.tool_id) if step.tool_id else None

            if s_status == StepRunStatus.SKIPPED:
                if step.node_id not in skipped_nodes:
                    skipped_nodes.append(step.node_id)
                evidence_type: EvidenceClassification = "application_observed"
                confirmed_by_provider: bool | None = None
                reason = (
                    step.output_metadata.get("skipped_reason", "skipped")
                    if step.output_metadata
                    else "skipped"
                )
                summary = f"Skipped ({reason})."
            elif s_status == StepRunStatus.INDETERMINATE:
                if step.node_id not in indeterminate_nodes:
                    indeterminate_nodes.append(step.node_id)
                evidence_type = "indeterminate"
                confirmed_by_provider = False
                summary = step.error_message or "Uncertain external side-effect outcome."
            elif step.tool_id is None:
                # Condition node
                evidence_type = "derived_condition_result"
                confirmed_by_provider = None
                if s_status == StepRunStatus.SUCCEEDED and step.node_id not in executed_nodes:
                    executed_nodes.append(step.node_id)
                if sanitized_out and isinstance(sanitized_out.get("result"), bool):
                    condition_decisions[step.node_id] = sanitized_out["result"]
                    summary = (
                        f"Condition evaluated to {sanitized_out['result']} "
                        f"(operator={sanitized_out.get('operator')})."
                    )
                else:
                    summary = step.error_message or f"Condition status: {s_status.value}."
            else:
                if s_status == StepRunStatus.SUCCEEDED and step.node_id not in executed_nodes:
                    executed_nodes.append(step.node_id)
                is_external = (
                    defn is not None
                    and defn.side_effect
                    in {
                        ToolSideEffect.EXTERNAL_WRITE,
                        ToolSideEffect.READ_ONLY,
                        ToolSideEffect.AI_GENERATION,
                    }
                    and defn.integration != "utility"
                )

                if s_status == StepRunStatus.SUCCEEDED and is_external:
                    evidence_type = "provider_confirmed"
                    confirmed_by_provider = True
                    if defn and defn.side_effect == ToolSideEffect.EXTERNAL_WRITE:
                        provider_confirmations.append(
                            {
                                "node_id": step.node_id,
                                "tool": step.tool_id,
                                "provider": defn.integration,
                                "message_id": (
                                    sanitized_out.get("message_id") if sanitized_out else None
                                ),
                                "sent_at": (
                                    sanitized_out.get("sent_at") if sanitized_out else None
                                ),
                                "confirmed_by_provider": True,
                            }
                        )
                else:
                    evidence_type = "application_observed"
                    confirmed_by_provider = False if s_status == StepRunStatus.FAILED else None

                summary = (
                    f"Executed {step.tool_id} ({s_status.value})"
                    if s_status == StepRunStatus.SUCCEEDED
                    else (step.error_message or f"Step {s_status.value}")
                )

            node_evidence.append(
                NodeEvidenceEntry(
                    node_id=step.node_id,
                    tool_id=step.tool_id,
                    attempt_number=step.attempt_number,
                    status=s_status,
                    evidence_type=evidence_type,
                    started_at=step.started_at,
                    completed_at=step.completed_at,
                    duration_ms=step.duration_ms,
                    provider_request_id=step.provider_request_id,
                    confirmed_by_provider=confirmed_by_provider,
                    summary=summary,
                    sanitized_output=sanitized_out,
                    error_category=step.error_category,
                    error_message=step.error_message,
                )
            )

        run_status = WorkflowRunStatus(run.status)
        is_complete = run_status not in {
            WorkflowRunStatus.PENDING,
            WorkflowRunStatus.RUNNING,
        }
        notes = [
            "Telegram acceptance proves provider API acceptance, not recipient read status."
        ]
        if indeterminate_nodes:
            notes.append(
                "One or more external side effects are indeterminate and require manual review."
            )

        return ExecutionEvidenceReport(
            run_id=run.id,
            workflow_id=run.workflow_id,
            workflow_version_id=run.workflow_version_id,
            workflow_version_number=version_number,
            workflow_name=workflow_name,
            trigger_source=run.trigger_source,
            scheduled_for=run.scheduled_for,
            status=run_status,
            is_complete=is_complete,
            started_at=run.started_at,
            completed_at=run.completed_at,
            error_message=run.error_message,
            executed_nodes=executed_nodes,
            skipped_nodes=skipped_nodes,
            indeterminate_nodes=indeterminate_nodes,
            condition_decisions=condition_decisions,
            provider_confirmations=provider_confirmations,
            node_evidence=node_evidence,
            notes=notes,
        )

    def build_receipt(self, run_id: uuid.UUID) -> ExecutionReceipt:
        report = self.build_evidence_report(run_id)
        return ExecutionReceipt(
            report=report,
            checksum=compute_receipt_checksum(report),
        )
