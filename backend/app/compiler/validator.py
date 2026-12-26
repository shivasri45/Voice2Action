"""Deterministic semantic, tool-contract, DAG, schedule, and reference validator."""

from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.compiler.catalog import get_tool_capability
from app.compiler.graph_validator import validate_workflow_graph
from app.compiler.reference_validator import validate_output_references
from app.compiler.schedule_validator import validate_schedule_trigger
from app.compiler.schemas import ValidateWorkflowResponse, ValidationIssue
from app.core.config import Settings
from app.schemas.workflow_spec import ActionNode, NodeOutputRef, WorkflowDefinition
from app.tools.schemas import ToolStatus


def _is_output_ref_dict(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value.keys()) == {"node_id", "path"}
        and isinstance(value.get("node_id"), str)
        and isinstance(value.get("path"), str)
    )


def _matches_json_type(value: Any, expected_type: str | None) -> bool:
    if expected_type is None:
        return True
    if _is_output_ref_dict(value) or isinstance(value, NodeOutputRef):
        return True  # Type compatibility checked by reference_validator
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def _validate_tool_params(node: ActionNode, issues: list[ValidationIssue]) -> None:
    capability = get_tool_capability(node.tool)
    if capability is None:
        issues.append(
            ValidationIssue(
                code="unknown_tool",
                path=f"nodes.{node.id}.tool",
                message=f"Tool '{node.tool}' is not in the capability catalog.",
            )
        )
        return

    if node.timeout_seconds > capability.timeout_seconds_max:
        issues.append(
            ValidationIssue(
                code="timeout_exceeds_tool_limit",
                path=f"nodes.{node.id}.timeout_seconds",
                message=(
                    f"Timeout ({node.timeout_seconds}s) exceeds tool '{node.tool}' "
                    f"limit ({capability.timeout_seconds_max}s)."
                ),
            )
        )

    schema = capability.input_schema
    properties: dict[str, Any] = schema.get("properties", {})
    required: list[str] = schema.get("required", [])

    for req_key in required:
        if req_key not in node.params:
            issues.append(
                ValidationIssue(
                    code="missing_required_param",
                    path=f"nodes.{node.id}.params.{req_key}",
                    message=f"Missing required parameter '{req_key}' for tool '{node.tool}'.",
                )
            )

    if schema.get("additionalProperties") is False:
        for key in node.params:
            if key not in properties:
                issues.append(
                    ValidationIssue(
                        code="unexpected_param",
                        path=f"nodes.{node.id}.params.{key}",
                        message=(f"Unexpected parameter '{key}' for tool '{node.tool}'."),
                    )
                )

    for key, val in node.params.items():
        if key not in properties or not isinstance(properties[key], dict):
            continue
        prop_schema = properties[key]
        expected_type = prop_schema.get("type")
        if not _matches_json_type(val, expected_type):
            issues.append(
                ValidationIssue(
                    code="invalid_param_type",
                    path=f"nodes.{node.id}.params.{key}",
                    message=(f"Parameter '{key}' expects type '{expected_type}'."),
                )
            )
            continue
        if isinstance(val, str):
            min_len = prop_schema.get("minLength")
            max_len = prop_schema.get("maxLength")
            if isinstance(min_len, int) and len(val.strip()) < min_len:
                issues.append(
                    ValidationIssue(
                        code="param_too_short",
                        path=f"nodes.{node.id}.params.{key}",
                        message=f"Parameter '{key}' must be at least {min_len} characters.",
                    )
                )
            if isinstance(max_len, int) and len(val) > max_len:
                issues.append(
                    ValidationIssue(
                        code="param_too_long",
                        path=f"nodes.{node.id}.params.{key}",
                        message=f"Parameter '{key}' exceeds max length {max_len}.",
                    )
                )
        if isinstance(val, int) and not isinstance(val, bool):
            minimum = prop_schema.get("minimum")
            maximum = prop_schema.get("maximum")
            if isinstance(minimum, int) and val < minimum:
                issues.append(
                    ValidationIssue(
                        code="param_below_minimum",
                        path=f"nodes.{node.id}.params.{key}",
                        message=f"Parameter '{key}' must be >= {minimum}.",
                    )
                )
            if isinstance(maximum, int) and val > maximum:
                issues.append(
                    ValidationIssue(
                        code="param_above_maximum",
                        path=f"nodes.{node.id}.params.{key}",
                        message=f"Parameter '{key}' must be <= {maximum}.",
                    )
                )


def validate_workflow_definition(
    raw_definition: dict[str, Any] | WorkflowDefinition,
    *,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[WorkflowDefinition | None, ValidateWorkflowResponse]:
    """Run full deterministic schema, semantic, DAG, schedule, and reference validation."""
    try:
        workflow = (
            raw_definition
            if isinstance(raw_definition, WorkflowDefinition)
            else WorkflowDefinition.model_validate(raw_definition)
        )
    except ValidationError as exc:
        issues = [
            ValidationIssue(
                code=err.get("type", "schema_validation_error"),
                path=".".join(str(part) for part in err.get("loc", ())) or "root",
                message=err.get("msg", "Invalid workflow schema."),
            )
            for err in exc.errors()
        ]
        return None, ValidateWorkflowResponse(valid=False, errors=issues)

    issues: list[ValidationIssue] = []

    if len(workflow.nodes) > settings.compiler_max_nodes:
        issues.append(
            ValidationIssue(
                code="max_nodes_exceeded",
                path="nodes",
                message=(
                    f"Workflow has {len(workflow.nodes)} nodes, exceeding limit "
                    f"of {settings.compiler_max_nodes}."
                ),
            )
        )

    for node in workflow.nodes:
        if isinstance(node, ActionNode):
            _validate_tool_params(node, issues)

    graph_res = validate_workflow_graph(workflow, max_depth=settings.compiler_max_depth)
    issues.extend(graph_res.issues)

    schedule_issues, schedule_preview = validate_schedule_trigger(workflow.trigger, now=now)
    issues.extend(schedule_issues)

    if not graph_res.issues:
        issues.extend(validate_output_references(workflow, graph_res.graph))

    integrations: set[str] = set()
    permissions: set[str] = set()
    warnings: list[str] = []

    for node in workflow.nodes:
        if isinstance(node, ActionNode):
            cap = get_tool_capability(node.tool, settings=settings)
            if cap is not None:
                integrations.add(cap.integration)
                permissions.update(cap.required_permissions)
                if cap.status == ToolStatus.PLANNED:
                    warnings.append(
                        f"Tool '{cap.id}' ({cap.integration}) is planned and unimplemented."
                    )
                elif cap.status == ToolStatus.IMPLEMENTED_UNCONFIGURED:
                    warnings.append(
                        f"Integration '{cap.integration}' is unconfigured for '{cap.id}'."
                    )
                elif cap.status == ToolStatus.CONFIGURED_UNVERIFIED:
                    warnings.append(
                        f"Integration '{cap.integration}' is configured but not yet verified."
                    )

    if issues:
        return None, ValidateWorkflowResponse(
            valid=False,
            execution_ready=False,
            errors=issues,
            warnings=warnings,
            required_integrations=sorted(integrations),
            required_permissions=sorted(permissions),
        )

    # Workflow execution engine is implemented in Phase 5+, so execution_ready remains False
    return workflow, ValidateWorkflowResponse(
        valid=True,
        execution_ready=False,
        errors=[],
        warnings=warnings,
        required_integrations=sorted(integrations),
        required_permissions=sorted(permissions),
        topological_order=graph_res.topological_order,
        schedule_preview=schedule_preview,
    )
