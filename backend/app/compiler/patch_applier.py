"""Deterministic patch application and full workflow validation."""

import copy

from pydantic import ValidationError

from app.compiler.patch_schema import (
    AddEdgeOp,
    AddNodeOp,
    RemoveEdgeOp,
    RemoveNodeOp,
    RenameWorkflowOp,
    UpdateConditionOp,
    UpdateNodeParamsOp,
    UpdateTriggerOp,
    WorkflowPatch,
)
from app.compiler.schemas import ValidationIssue
from app.compiler.validator import validate_workflow_definition
from app.core.config import Settings
from app.schemas.workflow_spec import (
    ActionNode,
    ConditionExpression,
    ConditionNode,
    ConditionOperator,
    ManualTrigger,
    ScheduledTrigger,
    WorkflowDefinition,
)


def apply_workflow_patch(
    base_definition: WorkflowDefinition,
    patch: WorkflowPatch,
    *,
    settings: Settings,
) -> tuple[WorkflowDefinition | None, list[ValidationIssue]]:
    """Apply patch operations to a deep copy and run full deterministic validation."""
    if patch.base_version != base_definition.version:
        return None, [
            ValidationIssue(
                code="stale_base_version",
                path="patch.base_version",
                message=(
                    f"Patch targets version {patch.base_version}, "
                    f"but base definition is version {base_definition.version}."
                ),
            )
        ]

    draft = copy.deepcopy(base_definition)
    issues: list[ValidationIssue] = []

    for idx, op in enumerate(patch.operations):
        if isinstance(op, RenameWorkflowOp):
            if op.name is not None:
                draft.name = op.name
            if op.description is not None:
                draft.description = op.description

        elif isinstance(op, UpdateTriggerOp):
            target_type = op.trigger_type or draft.trigger.type
            if target_type == "manual":
                draft.trigger = ManualTrigger()
            else:
                curr_cron = (
                    draft.trigger.cron
                    if isinstance(draft.trigger, ScheduledTrigger)
                    else "0 9 * * *"
                )
                curr_tz = (
                    draft.trigger.timezone
                    if isinstance(draft.trigger, ScheduledTrigger)
                    else "UTC"
                )
                try:
                    draft.trigger = ScheduledTrigger(
                        cron=op.cron or curr_cron,
                        timezone=op.timezone or curr_tz,
                    )
                except ValidationError as exc:
                    issues.append(
                        ValidationIssue(
                            code="invalid_trigger_patch",
                            path=f"operations[{idx}]",
                            message=f"Invalid trigger update: {exc}",
                        )
                    )

        elif isinstance(op, UpdateNodeParamsOp):
            node = next((n for n in draft.nodes if n.id == op.node_id), None)
            if node is None:
                issues.append(
                    ValidationIssue(
                        code="unknown_node",
                        path=f"operations[{idx}].node_id",
                        message=f"Node '{op.node_id}' does not exist.",
                    )
                )
                continue
            if not isinstance(node, ActionNode):
                issues.append(
                    ValidationIssue(
                        code="not_action_node",
                        path=f"operations[{idx}].node_id",
                        message=f"Node '{op.node_id}' is not an action node.",
                    )
                )
                continue
            if op.replace_all:
                node.params = dict(op.params)
            else:
                merged = dict(node.params)
                merged.update(op.params)
                node.params = merged

        elif isinstance(op, UpdateConditionOp):
            node = next((n for n in draft.nodes if n.id == op.node_id), None)
            if node is None:
                issues.append(
                    ValidationIssue(
                        code="unknown_node",
                        path=f"operations[{idx}].node_id",
                        message=f"Node '{op.node_id}' does not exist.",
                    )
                )
                continue
            if not isinstance(node, ConditionNode):
                issues.append(
                    ValidationIssue(
                        code="not_condition_node",
                        path=f"operations[{idx}].node_id",
                        message=f"Node '{op.node_id}' is not a condition node.",
                    )
                )
                continue
            if op.condition is not None:
                node.condition = op.condition
            else:
                try:
                    new_left = op.left if op.left is not None else node.condition.left
                    new_op = (
                        ConditionOperator(op.operator)
                        if op.operator is not None
                        else node.condition.operator
                    )
                    new_right = op.right if op.right is not None else node.condition.right
                    node.condition = ConditionExpression(
                        left=new_left,
                        operator=new_op,
                        right=new_right,
                    )
                except (ValidationError, ValueError) as exc:
                    issues.append(
                        ValidationIssue(
                            code="invalid_condition_patch",
                            path=f"operations[{idx}]",
                            message=f"Invalid condition update: {exc}",
                        )
                    )

        elif isinstance(op, AddNodeOp):
            if any(n.id == op.node.id for n in draft.nodes):
                issues.append(
                    ValidationIssue(
                        code="duplicate_node_id",
                        path=f"operations[{idx}].node.id",
                        message=f"Node '{op.node.id}' already exists.",
                    )
                )
                continue
            draft.nodes.append(op.node)

        elif isinstance(op, RemoveNodeOp):
            if not any(n.id == op.node_id for n in draft.nodes):
                issues.append(
                    ValidationIssue(
                        code="unknown_node",
                        path=f"operations[{idx}].node_id",
                        message=f"Node '{op.node_id}' does not exist.",
                    )
                )
                continue
            draft.nodes = [n for n in draft.nodes if n.id != op.node_id]
            draft.edges = [
                e for e in draft.edges if e.source != op.node_id and e.target != op.node_id
            ]

        elif isinstance(op, AddEdgeOp):
            exists = any(
                e.source == op.edge.source
                and e.target == op.edge.target
                and e.branch == op.edge.branch
                for e in draft.edges
            )
            if not exists:
                draft.edges.append(op.edge)

        elif isinstance(op, RemoveEdgeOp):
            before_len = len(draft.edges)
            draft.edges = [
                e
                for e in draft.edges
                if not (
                    e.source == op.source
                    and e.target == op.target
                    and (op.branch is None or e.branch == op.branch)
                )
            ]
            if len(draft.edges) == before_len:
                issues.append(
                    ValidationIssue(
                        code="unknown_edge",
                        path=f"operations[{idx}]",
                        message=f"Edge '{op.source} -> {op.target}' does not exist.",
                    )
                )

    if issues:
        return None, issues

    validated, val_resp = validate_workflow_definition(
        draft.model_dump(mode="json"),
        settings=settings,
    )
    if not val_resp.valid or validated is None:
        return None, val_resp.errors

    return validated, []
