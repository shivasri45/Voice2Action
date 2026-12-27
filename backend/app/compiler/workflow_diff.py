"""Deterministic backend semantic diff calculator between two WorkflowDefinitions."""

from app.compiler.patch_schema import SemanticChangeItem, WorkflowSemanticDiff
from app.compiler.schedule_validator import _describe_cron
from app.core.config import Settings
from app.engine.preflight import summarize_version_requirements
from app.schemas.workflow_spec import (
    ActionNode,
    ConditionNode,
    ManualTrigger,
    ScheduledTrigger,
    WorkflowDefinition,
)
from app.tools.registry import ToolRegistry


def _trigger_label(definition: WorkflowDefinition) -> str:
    trig = definition.trigger
    if isinstance(trig, ManualTrigger):
        return "Manual trigger"
    assert isinstance(trig, ScheduledTrigger)
    return _describe_cron(trig.cron, trig.timezone)


def compute_semantic_diff(
    before: WorkflowDefinition,
    after: WorkflowDefinition,
    *,
    registry: ToolRegistry,
    settings: Settings,
) -> WorkflowSemanticDiff:
    """Compute authoritative structural, semantic, permission, and schedule diffs."""
    changes: list[SemanticChangeItem] = []
    node_diff_status: dict[str, str] = {}
    schedule_affected = False

    if before.name != after.name:
        changes.append(
            SemanticChangeItem(
                category="metadata",
                field="name",
                before=before.name,
                after=after.name,
                summary=f"Workflow renamed from '{before.name}' to '{after.name}'.",
            )
        )
    if before.description != after.description:
        changes.append(
            SemanticChangeItem(
                category="metadata",
                field="description",
                before=before.description,
                after=after.description,
                summary="Workflow description updated.",
            )
        )

    if before.trigger.model_dump(mode="json") != after.trigger.model_dump(mode="json"):
        schedule_affected = True
        b_label = _trigger_label(before)
        a_label = _trigger_label(after)
        changes.append(
            SemanticChangeItem(
                category="schedule",
                field="trigger",
                before=b_label,
                after=a_label,
                summary=f"Schedule changed from '{b_label}' to '{a_label}'.",
            )
        )

    before_nodes = {n.id: n for n in before.nodes}
    after_nodes = {n.id: n for n in after.nodes}

    for nid, b_node in before_nodes.items():
        if nid not in after_nodes:
            node_diff_status[nid] = "removed"
            changes.append(
                SemanticChangeItem(
                    category="node_removed",
                    node_id=nid,
                    before=b_node.model_dump(mode="json"),
                    after=None,
                    summary=f"Removed node '{nid}'.",
                )
            )

    for nid, a_node in after_nodes.items():
        if nid not in before_nodes:
            node_diff_status[nid] = "added"
            changes.append(
                SemanticChangeItem(
                    category="node_added",
                    node_id=nid,
                    before=None,
                    after=a_node.model_dump(mode="json"),
                    summary=f"Added node '{nid}'.",
                )
            )
            continue

        b_node = before_nodes[nid]
        if type(b_node) is not type(a_node):
            node_diff_status[nid] = "modified"
            changes.append(
                SemanticChangeItem(
                    category="node_params",
                    node_id=nid,
                    before=b_node.type,
                    after=a_node.type,
                    summary=(
                        f"Node '{nid}' type changed from '{b_node.type}' to '{a_node.type}'."
                    ),
                )
            )
            continue

        modified = False
        if isinstance(b_node, ActionNode) and isinstance(a_node, ActionNode):
            if b_node.tool != a_node.tool:
                modified = True
                changes.append(
                    SemanticChangeItem(
                        category="node_params",
                        node_id=nid,
                        field="tool",
                        before=b_node.tool,
                        after=a_node.tool,
                        summary=(
                            f"Node '{nid}' tool changed from '{b_node.tool}' "
                            f"to '{a_node.tool}'."
                        ),
                    )
                )
            if b_node.params != a_node.params:
                modified = True
                changes.append(
                    SemanticChangeItem(
                        category="node_params",
                        node_id=nid,
                        field="params",
                        before=b_node.params,
                        after=a_node.params,
                        summary=f"Parameters updated on node '{nid}'.",
                    )
                )
        elif (
            isinstance(b_node, ConditionNode)
            and isinstance(a_node, ConditionNode)
            and b_node.condition != a_node.condition
        ):
            modified = True
            changes.append(
                SemanticChangeItem(
                    category="condition",
                    node_id=nid,
                    field="condition",
                    before=b_node.condition.model_dump(mode="json"),
                    after=a_node.condition.model_dump(mode="json"),
                    summary=f"Condition updated on node '{nid}'.",
                )
            )

        node_diff_status[nid] = "modified" if modified else "unchanged"

    before_edges = {(e.source, e.target, e.branch) for e in before.edges}
    after_edges = {(e.source, e.target, e.branch) for e in after.edges}
    for edge in sorted(before_edges - after_edges, key=lambda x: (x[0], x[1], x[2] or "")):
        changes.append(
            SemanticChangeItem(
                category="edge",
                before=f"{edge[0]} -> {edge[1]} ({edge[2] or 'default'})",
                after=None,
                summary=f"Removed edge {edge[0]} -> {edge[1]}.",
            )
        )
    for edge in sorted(after_edges - before_edges, key=lambda x: (x[0], x[1], x[2] or "")):
        changes.append(
            SemanticChangeItem(
                category="edge",
                before=None,
                after=f"{edge[0]} -> {edge[1]} ({edge[2] or 'default'})",
                summary=f"Added edge {edge[0]} -> {edge[1]}.",
            )
        )

    _, before_caps, before_dests, _ = summarize_version_requirements(before, registry, settings)
    _, after_caps, after_dests, _ = summarize_version_requirements(after, registry, settings)
    added_perms = sorted(set(after_caps) - set(before_caps))
    removed_perms = sorted(set(before_caps) - set(after_caps))
    permissions_changed = bool(added_perms or removed_perms)
    if permissions_changed:
        changes.append(
            SemanticChangeItem(
                category="permissions",
                before=before_caps,
                after=after_caps,
                summary="Required workflow permissions changed.",
            )
        )

    if before_dests != after_dests:
        changes.append(
            SemanticChangeItem(
                category="destination",
                before=before_dests,
                after=after_dests,
                summary="Approved external destinations changed.",
            )
        )

    executable_changed = any(c.category != "metadata" for c in changes)
    return WorkflowSemanticDiff(
        changes=changes,
        node_diff_status=node_diff_status,  # type: ignore[arg-type]
        requires_new_approval=executable_changed,
        schedule_affected=schedule_affected,
        permissions_changed=permissions_changed,
        added_permissions=added_perms,
        removed_permissions=removed_perms,
    )
