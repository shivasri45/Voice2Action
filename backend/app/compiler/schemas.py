"""Pydantic contracts for compiler input, output, validation, and tool catalog."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.compiler.catalog import ToolCapability
from app.schemas.workflow_spec import WorkflowDefinition


class CompileRequest(BaseModel):
    """Request payload for POST /api/v1/compiler/compile."""

    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(..., min_length=1, max_length=2000)
    language_code: str | None = Field(default=None, max_length=16)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    clarifications: dict[str, str] = Field(default_factory=dict)


class ClarificationQuestion(BaseModel):
    """Structured clarification question for missing required workflow details."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=64)
    field: str = Field(..., min_length=1, max_length=128)
    question: str = Field(..., min_length=1, max_length=500)
    required: bool = True


class ValidationIssue(BaseModel):
    """Deterministic validation error with machine-readable code and path."""

    model_config = ConfigDict(extra="forbid")

    code: str
    path: str
    message: str


class SchedulePreview(BaseModel):
    """Human-readable schedule summary and upcoming run timestamps."""

    model_config = ConfigDict(extra="forbid")

    cron: str
    timezone: str
    summary: str
    next_runs: list[str] = Field(default_factory=list)


class CompiledResult(BaseModel):
    """Successful compilation result containing a validated draft workflow."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["compiled"] = "compiled"
    workflow: WorkflowDefinition
    summary: str
    warnings: list[str] = Field(default_factory=list)
    required_integrations: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    schedule_preview: SchedulePreview | None = None
    execution_ready: bool = False
    topological_order: list[str] = Field(default_factory=list)


class NeedsClarificationResult(BaseModel):
    """Compilation paused because required information is missing."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["needs_clarification"] = "needs_clarification"
    questions: list[ClarificationQuestion] = Field(..., min_length=1, max_length=5)
    partial_summary: str | None = None


class UnsupportedResult(BaseModel):
    """Instruction requires capabilities or trigger types outside platform support."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["unsupported"] = "unsupported"
    reason: str
    unsupported_capabilities: list[str] = Field(default_factory=list)


class InvalidCompilationResult(BaseModel):
    """Generated workflow failed deterministic validation after bounded correction."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["invalid"] = "invalid"
    reason: str
    errors: list[ValidationIssue] = Field(default_factory=list)


CompileResult = Annotated[
    CompiledResult | NeedsClarificationResult | UnsupportedResult | InvalidCompilationResult,
    Field(discriminator="status"),
]


class ValidateWorkflowRequest(BaseModel):
    """Request payload for POST /api/v1/compiler/validate."""

    model_config = ConfigDict(extra="forbid")

    definition: dict[str, Any]


class ValidateWorkflowResponse(BaseModel):
    """Deterministic validation result for a workflow definition."""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    execution_ready: bool = False
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    required_integrations: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    topological_order: list[str] = Field(default_factory=list)
    schedule_preview: SchedulePreview | None = None


class ToolCatalogResponse(BaseModel):
    """Response payload for GET /api/v1/tools/catalog."""

    model_config = ConfigDict(extra="forbid")

    tools: list[ToolCapability]


class LLMCompilerEnvelope(BaseModel):
    """Raw structured output expected from Sarvam LLM before deterministic validation."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["compiled", "needs_clarification", "unsupported"]
    summary: str | None = None
    workflow: dict[str, Any] | None = None
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    reason: str | None = None
    unsupported_capabilities: list[str] = Field(default_factory=list)
