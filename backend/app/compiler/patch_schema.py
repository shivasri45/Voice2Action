"""Strongly typed schemas for natural-language workflow patching and semantic diffs."""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.compiler.schemas import ClarificationQuestion, ValidationIssue
from app.schemas.workflow_spec import (
    NODE_ID_PATTERN,
    TOOL_NAME_PATTERN,
    ActionNode,
    ConditionExpression,
    ConditionNode,
    WorkflowDefinition,
    WorkflowEdge,
)


class UpdateTriggerOp(BaseModel):
    """Patch operation updating workflow trigger configuration."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["update_trigger"] = "update_trigger"
    trigger_type: Literal["manual", "schedule"] | None = None
    cron: str | None = Field(default=None, min_length=9, max_length=100)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)


class UpdateNodeParamsOp(BaseModel):
    """Patch operation updating parameters of an existing action node."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["update_node_parameters"] = "update_node_parameters"
    node_id: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    params: dict[str, Any] = Field(default_factory=dict)
    replace_all: bool = False


class UpdateConditionOp(BaseModel):
    """Patch operation updating an existing condition node expression."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["update_condition"] = "update_condition"
    node_id: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    condition: ConditionExpression | None = None
    left: Any | None = None
    operator: str | None = None
    right: Any | None = None


class AddNodeOp(BaseModel):
    """Patch operation adding a validated action or condition node."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["add_node"] = "add_node"
    node: ActionNode | ConditionNode


class RemoveNodeOp(BaseModel):
    """Patch operation removing an existing node and its incident edges."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["remove_node"] = "remove_node"
    node_id: str = Field(..., pattern=NODE_ID_PATTERN.pattern)


class AddEdgeOp(BaseModel):
    """Patch operation adding a directed edge between existing nodes."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["add_edge"] = "add_edge"
    edge: WorkflowEdge


class RemoveEdgeOp(BaseModel):
    """Patch operation removing an existing directed edge."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["remove_edge"] = "remove_edge"
    source: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    target: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    branch: Literal["true", "false"] | None = None


class RenameWorkflowOp(BaseModel):
    """Patch operation updating workflow name or description."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["rename_workflow"] = "rename_workflow"
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


PatchOperation = Annotated[
    UpdateTriggerOp
    | UpdateNodeParamsOp
    | UpdateConditionOp
    | AddNodeOp
    | RemoveNodeOp
    | AddEdgeOp
    | RemoveEdgeOp
    | RenameWorkflowOp,
    Field(discriminator="operation"),
]


class WorkflowPatch(BaseModel):
    """Bounded, strongly typed patch bound to a base workflow version."""

    model_config = ConfigDict(extra="forbid")

    base_version: int = Field(..., ge=1)
    operations: list[PatchOperation] = Field(..., min_length=1, max_length=20)


class LLMPatchEnvelope(BaseModel):
    """Structured output contract returned by Sarvam LLM during patch generation."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["patched", "needs_clarification", "unsupported"]
    summary: str = ""
    patch: WorkflowPatch | None = None
    questions: list[ClarificationQuestion] = Field(default_factory=list, max_length=5)
    reason: str | None = None


class SemanticChangeItem(BaseModel):
    """Single deterministic semantic difference between two workflow versions."""

    model_config = ConfigDict(extra="forbid")

    category: Literal[
        "schedule",
        "node_added",
        "node_removed",
        "node_params",
        "condition",
        "edge",
        "permissions",
        "destination",
        "metadata",
    ]
    node_id: str | None = None
    field: str | None = None
    before: Any = None
    after: Any = None
    summary: str


class WorkflowSemanticDiff(BaseModel):
    """Authoritative backend-computed semantic diff between two definitions."""

    model_config = ConfigDict(extra="forbid")

    changes: list[SemanticChangeItem] = Field(default_factory=list)
    node_diff_status: dict[str, Literal["unchanged", "added", "removed", "modified"]] = Field(
        default_factory=dict
    )
    requires_new_approval: bool = False
    schedule_affected: bool = False
    permissions_changed: bool = False
    added_permissions: list[str] = Field(default_factory=list)
    removed_permissions: list[str] = Field(default_factory=list)


class PatchPreviewRequest(BaseModel):
    """Request payload for POST /api/v1/workflows/{workflow_id}/patch/preview."""

    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(..., min_length=1, max_length=2000)
    base_version_id: uuid.UUID | None = None
    clarifications: dict[str, str] = Field(default_factory=dict)


class PatchPreviewResponse(BaseModel):
    """Response payload for patch preview, clarification, or rejection."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "needs_clarification", "unsupported", "invalid"]
    proposal_id: str | None = None
    base_version_id: uuid.UUID
    base_version_number: int
    summary: str = ""
    patch: WorkflowPatch | None = None
    proposed_definition: WorkflowDefinition | None = None
    diff: WorkflowSemanticDiff | None = None
    validation_errors: list[ValidationIssue] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    reason: str | None = None


class PatchCommitRequest(BaseModel):
    """Request payload for POST /api/v1/workflows/{workflow_id}/patch/commit."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: str = Field(..., min_length=8, max_length=128)


class VersionCompareResponse(BaseModel):
    """Response payload for GET /api/v1/workflows/{workflow_id}/diff."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: uuid.UUID
    from_version_id: uuid.UUID
    from_version_number: int
    to_version_id: uuid.UUID
    to_version_number: int
    diff: WorkflowSemanticDiff


_ = TOOL_NAME_PATTERN
