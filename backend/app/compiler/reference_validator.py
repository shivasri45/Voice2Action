"""Deterministic validator for upstream NodeOutputRef and condition operand types."""

from typing import Any

import networkx as nx

from app.compiler.catalog import get_tool_capability
from app.compiler.schemas import ValidationIssue
from app.schemas.workflow_spec import (
    ActionNode,
    ConditionNode,
    ConditionOperator,
    NodeOutputRef,
    WorkflowDefinition,
)

_NUMERIC_OPS = frozenset(
    {
        ConditionOperator.GT,
        ConditionOperator.GTE,
        ConditionOperator.LT,
        ConditionOperator.LTE,
    }
)
_CONTAINS_OPS = frozenset({ConditionOperator.CONTAINS, ConditionOperator.NOT_CONTAINS})
_EMPTY_OPS = frozenset({ConditionOperator.IS_EMPTY, ConditionOperator.IS_NOT_EMPTY})


def _resolve_output_field_type(node: ActionNode, path: str) -> tuple[str | None, str | None]:
    """Resolve top-level output field type from tool catalog output_schema."""
    capability = get_tool_capability(node.tool)
    if capability is None:
        return None, f"Unknown tool '{node.tool}'."

    root_field = path.split(".", 1)[0]
    properties = capability.output_schema.get("properties", {})
    if root_field not in properties:
        return None, (f"Tool '{node.tool}' output schema has no field '{root_field}'.")
    field_schema = properties[root_field]
    field_type = field_schema.get("type") if isinstance(field_schema, dict) else None
    return field_type, None


def _python_type_name(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def _types_compatible(source_type: str | None, expected_type: str | None) -> bool:
    if source_type is None or expected_type is None:
        return True
    if source_type == expected_type:
        return True
    return expected_type == "number" and source_type == "integer"


def _extract_param_refs(value: Any, prefix: str) -> list[tuple[str, NodeOutputRef]]:
    refs: list[tuple[str, NodeOutputRef]] = []
    if isinstance(value, NodeOutputRef):
        refs.append((prefix, value))
    elif isinstance(value, dict):
        if (
            set(value.keys()) == {"node_id", "path"}
            and isinstance(value.get("node_id"), str)
            and isinstance(value.get("path"), str)
        ):
            refs.append((prefix, NodeOutputRef.model_validate(value)))
        else:
            for k, v in value.items():
                refs.extend(_extract_param_refs(v, f"{prefix}.{k}"))
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            refs.extend(_extract_param_refs(item, f"{prefix}[{idx}]"))
    return refs


def validate_output_references(
    workflow: WorkflowDefinition,
    graph: nx.DiGraph,
) -> list[ValidationIssue]:
    """Validate all NodeOutputRef targets, ancestors, output fields, and types."""
    issues: list[ValidationIssue] = []
    node_map = {node.id: node for node in workflow.nodes}

    for node in workflow.nodes:
        ancestors = nx.ancestors(graph, node.id) if node.id in graph else set()

        if isinstance(node, ActionNode):
            capability = get_tool_capability(node.tool)
            input_props = capability.input_schema.get("properties", {}) if capability else {}
            for param_path, ref in _extract_param_refs(node.params, f"nodes.{node.id}.params"):
                src_type = _validate_single_ref(
                    ref=ref,
                    consumer_id=node.id,
                    path=param_path,
                    ancestors=ancestors,
                    node_map=node_map,
                    issues=issues,
                )
                param_name = param_path.removeprefix(f"nodes.{node.id}.params.").split(".", 1)[
                    0
                ]
                if (
                    src_type is not None
                    and param_name in input_props
                    and isinstance(input_props[param_name], dict)
                ):
                    expected = input_props[param_name].get("type")
                    if not _types_compatible(src_type, expected):
                        issues.append(
                            ValidationIssue(
                                code="incompatible_reference_type",
                                path=param_path,
                                message=(
                                    f"Reference '{ref.node_id}.{ref.path}' has type "
                                    f"'{src_type}', expected '{expected}'."
                                ),
                            )
                        )

        elif isinstance(node, ConditionNode):
            cond = node.condition
            left_type: str | None = None
            if isinstance(cond.left, NodeOutputRef):
                left_type = _validate_single_ref(
                    ref=cond.left,
                    consumer_id=node.id,
                    path=f"nodes.{node.id}.condition.left",
                    ancestors=ancestors,
                    node_map=node_map,
                    issues=issues,
                )
            else:
                left_type = _python_type_name(cond.left)

            right_type: str | None = None
            if isinstance(cond.right, NodeOutputRef):
                right_type = _validate_single_ref(
                    ref=cond.right,
                    consumer_id=node.id,
                    path=f"nodes.{node.id}.condition.right",
                    ancestors=ancestors,
                    node_map=node_map,
                    issues=issues,
                )
            elif cond.right is not None:
                right_type = _python_type_name(cond.right)

            if cond.operator in _NUMERIC_OPS:
                if left_type not in (None, "integer", "number"):
                    issues.append(
                        ValidationIssue(
                            code="invalid_condition_operand_type",
                            path=f"nodes.{node.id}.condition.left",
                            message=(
                                f"Numeric operator '{cond.operator.value}' requires numeric "
                                f"left operand, got '{left_type}'."
                            ),
                        )
                    )
                if right_type not in (None, "integer", "number"):
                    issues.append(
                        ValidationIssue(
                            code="invalid_condition_operand_type",
                            path=f"nodes.{node.id}.condition.right",
                            message=(
                                f"Numeric operator '{cond.operator.value}' requires numeric "
                                f"right operand, got '{right_type}'."
                            ),
                        )
                    )
            elif cond.operator in _CONTAINS_OPS:
                if left_type not in (None, "string", "array"):
                    issues.append(
                        ValidationIssue(
                            code="invalid_condition_operand_type",
                            path=f"nodes.{node.id}.condition.left",
                            message=(
                                f"Operator '{cond.operator.value}' requires string or array "
                                f"left operand, got '{left_type}'."
                            ),
                        )
                    )
            elif cond.operator in _EMPTY_OPS and left_type not in (
                None,
                "string",
                "array",
                "object",
            ):
                issues.append(
                    ValidationIssue(
                        code="invalid_condition_operand_type",
                        path=f"nodes.{node.id}.condition.left",
                        message=(
                            f"Operator '{cond.operator.value}' requires string, array, or "
                            f"object operand, got '{left_type}'."
                        ),
                    )
                )

    return issues


def _validate_single_ref(
    *,
    ref: NodeOutputRef,
    consumer_id: str,
    path: str,
    ancestors: set[str],
    node_map: dict[str, Any],
    issues: list[ValidationIssue],
) -> str | None:
    if ref.node_id not in node_map:
        issues.append(
            ValidationIssue(
                code="unknown_reference_node",
                path=path,
                message=f"Reference points to unknown node '{ref.node_id}'.",
            )
        )
        return None
    if ref.node_id == consumer_id:
        issues.append(
            ValidationIssue(
                code="self_reference",
                path=path,
                message=f"Node '{consumer_id}' cannot reference its own output.",
            )
        )
        return None
    if ref.node_id not in ancestors:
        issues.append(
            ValidationIssue(
                code="non_ancestor_reference",
                path=path,
                message=(
                    f"Node '{consumer_id}' references '{ref.node_id}', which is not "
                    "an upstream dependency."
                ),
            )
        )
        return None

    target_node = node_map[ref.node_id]
    if not isinstance(target_node, ActionNode):
        issues.append(
            ValidationIssue(
                code="invalid_reference_source_type",
                path=path,
                message=f"Condition node '{ref.node_id}' does not produce tool outputs.",
            )
        )
        return None

    field_type, err = _resolve_output_field_type(target_node, ref.path)
    if err is not None:
        issues.append(
            ValidationIssue(
                code="unknown_output_field",
                path=path,
                message=err,
            )
        )
        return None
    return field_type
