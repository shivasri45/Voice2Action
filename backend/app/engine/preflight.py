"""Deterministic preflight validation and workflow-version approval checks."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.compiler.validator import validate_workflow_definition
from app.core.config import Settings
from app.models.workflow import (
    Workflow,
    WorkflowStatus,
    WorkflowVersion,
    WorkflowVersionApproval,
)
from app.schemas.workflow_spec import ActionNode, NodeOutputRef, WorkflowDefinition
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSideEffect, ToolStatus


class PreflightCheckResult(BaseModel):
    """Structured preflight report returned by API and used before execution."""

    model_config = ConfigDict(extra="forbid")

    ready: bool
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    approved: bool
    approval_id: uuid.UUID | None = None
    required_tools: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    approved_destinations: dict[str, str] = Field(default_factory=dict)
    has_external_side_effects: bool = False
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _contains_output_ref(value: Any) -> bool:
    if isinstance(value, NodeOutputRef):
        return True
    if isinstance(value, dict):
        if (
            set(value.keys()) == {"node_id", "path"}
            and isinstance(value.get("node_id"), str)
            and isinstance(value.get("path"), str)
        ):
            return True
        return any(_contains_output_ref(v) for v in value.values())
    if isinstance(value, list):
        return any(_contains_output_ref(item) for item in value)
    return False


def summarize_version_requirements(
    definition: WorkflowDefinition,
    registry: ToolRegistry,
    settings: Settings,
) -> tuple[list[str], list[str], dict[str, str], dict[str, Any]]:
    """Extract required tools, capabilities, destinations, and side-effect boundaries."""
    tools: list[str] = []
    capabilities: list[str] = []
    destinations: dict[str, str] = {}
    side_effects: dict[str, str] = {}

    for node in definition.nodes:
        if not isinstance(node, ActionNode):
            continue
        if node.tool not in tools:
            tools.append(node.tool)
        defn = registry.get_definition(node.tool)
        if defn is None:
            continue
        for perm in defn.required_permissions:
            if perm not in capabilities:
                capabilities.append(perm)
        side_effects[node.tool] = defn.side_effect.value
        if node.tool == "telegram.send_message" and settings.telegram_allowed_chat_id:
            destinations["telegram"] = settings.telegram_allowed_chat_id

    boundaries = {
        "side_effects_by_tool": side_effects,
        "has_external_write": any(
            v == ToolSideEffect.EXTERNAL_WRITE.value for v in side_effects.values()
        ),
    }
    return tools, capabilities, destinations, boundaries


def run_preflight_checks(
    *,
    workflow: Workflow,
    version: WorkflowVersion,
    approval: WorkflowVersionApproval | None,
    registry: ToolRegistry,
    settings: Settings,
    verified_integrations: dict[str, bool] | None = None,
) -> PreflightCheckResult:
    """Perform deterministic preflight validation without executing any side-effect tools."""
    errors: list[str] = []
    warnings: list[str] = []

    if workflow.status == WorkflowStatus.ARCHIVED.value:
        errors.append("Archived workflows cannot be executed.")

    try:
        definition = WorkflowDefinition.model_validate(version.definition)
    except ValidationError as exc:
        errors.append(f"Stored workflow definition is invalid: {exc}")
        return PreflightCheckResult(
            ready=False,
            workflow_id=workflow.id,
            workflow_version_id=version.id,
            approved=False,
            errors=errors,
        )

    if len(definition.nodes) > settings.compiler_max_nodes:
        errors.append(
            f"Workflow node count ({len(definition.nodes)}) exceeds limit "
            f"({settings.compiler_max_nodes})."
        )

    _, validation = validate_workflow_definition(
        definition,
        settings=settings,
    )
    if not validation.valid:
        for issue in validation.issues:
            errors.append(f"{issue.path}: {issue.message}")

    req_tools, req_caps, expected_dests, _ = summarize_version_requirements(
        definition, registry, settings
    )
    has_external = False

    for node in definition.nodes:
        if not isinstance(node, ActionNode):
            continue
        defn = registry.get_definition(node.tool)
        if defn is None or not registry.has_handler(node.tool):
            errors.append(f"Node '{node.id}': tool '{node.tool}' has no registered handler.")
            continue

        if defn.side_effect == ToolSideEffect.EXTERNAL_WRITE:
            has_external = True

        tool_status = registry.resolve_status(
            node.tool,
            settings=settings,
            verified_integrations=verified_integrations,
        )
        if tool_status == ToolStatus.IMPLEMENTED_UNCONFIGURED:
            errors.append(
                f"Node '{node.id}': integration '{defn.integration}' for tool '{node.tool}' "
                "is not configured."
            )
        elif tool_status == ToolStatus.UNAVAILABLE:
            errors.append(
                f"Node '{node.id}': integration '{defn.integration}' is unavailable "
                "(verification failed)."
            )
        elif tool_status == ToolStatus.CONFIGURED_UNVERIFIED:
            warnings.append(
                f"Integration '{defn.integration}' for tool '{node.tool}' is configured "
                "but not yet verified."
            )

        # Validate static parameters if no dynamic NodeOutputRef is embedded
        if not _contains_output_ref(node.params):
            try:
                defn.input_model.model_validate(node.params)
            except ValidationError as exc:
                errors.append(
                    f"Node '{node.id}': invalid static parameters for '{node.tool}': {exc}"
                )

        if node.tool == "telegram.send_message":
            requested_chat = node.params.get("chat_id")
            if (
                requested_chat is not None
                and isinstance(requested_chat, str)
                and settings.telegram_allowed_chat_id
                and requested_chat != settings.telegram_allowed_chat_id
            ):
                errors.append(
                    f"Node '{node.id}': requested Telegram chat_id is outside "
                    "approved destination."
                )

    is_approved = False
    approval_id: uuid.UUID | None = None
    if approval is None or approval.revoked_at is not None:
        errors.append(
            "Workflow version has not been approved for execution. "
            "Review and approve this exact version first."
        )
    elif approval.workflow_version_id != version.id:
        errors.append("Approval does not match the requested immutable workflow version.")
    else:
        missing_tools = [t for t in req_tools if t not in approval.approved_tools]
        missing_caps = [c for c in req_caps if c not in approval.approved_capabilities]
        dest_mismatch = any(
            approval.approved_destinations.get(k) != v for k, v in expected_dests.items()
        )
        if missing_tools or missing_caps or dest_mismatch:
            errors.append(
                "Stored version approval does not cover all required tools, capabilities, "
                "or approved destinations."
            )
        else:
            is_approved = True
            approval_id = approval.id

    return PreflightCheckResult(
        ready=len(errors) == 0 and is_approved,
        workflow_id=workflow.id,
        workflow_version_id=version.id,
        approved=is_approved,
        approval_id=approval_id,
        required_tools=req_tools,
        required_capabilities=req_caps,
        approved_destinations=expected_dests,
        has_external_side_effects=has_external,
        errors=errors,
        warnings=warnings,
    )
