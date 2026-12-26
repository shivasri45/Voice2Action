"""NetworkX-based DAG structural and branch semantics validator."""

from dataclasses import dataclass

import networkx as nx

from app.compiler.schemas import ValidationIssue
from app.schemas.workflow_spec import ConditionNode, WorkflowDefinition


@dataclass(frozen=True)
class GraphValidationResult:
    """Result of deterministic DAG validation."""

    issues: list[ValidationIssue]
    topological_order: list[str]
    graph: nx.DiGraph


def validate_workflow_graph(
    workflow: WorkflowDefinition,
    *,
    max_depth: int = 12,
) -> GraphValidationResult:
    """Validate DAG acyclicity, depth, connectivity, and join/branch rules."""
    issues: list[ValidationIssue] = []
    graph = nx.DiGraph()

    node_map = {node.id: node for node in workflow.nodes}
    for node in workflow.nodes:
        graph.add_node(node.id, node_type=node.type)

    branch_counts: dict[tuple[str, str], int] = {}
    for idx, edge in enumerate(workflow.edges):
        if edge.source not in node_map or edge.target not in node_map:
            issues.append(
                ValidationIssue(
                    code="invalid_edge_endpoint",
                    path=f"edges[{idx}]",
                    message=f"Edge '{edge.source} -> {edge.target}' references unknown node.",
                )
            )
            continue
        if edge.source == edge.target:
            issues.append(
                ValidationIssue(
                    code="self_loop",
                    path=f"edges[{idx}]",
                    message=f"Self-loop detected on node '{edge.source}'.",
                )
            )
            continue

        if edge.branch is not None:
            key = (edge.source, edge.branch)
            branch_counts[key] = branch_counts.get(key, 0) + 1
            if branch_counts[key] > 1:
                issues.append(
                    ValidationIssue(
                        code="duplicate_condition_branch",
                        path=f"edges[{idx}].branch",
                        message=(
                            f"Condition node '{edge.source}' already has a "
                            f"'{edge.branch}' branch edge."
                        ),
                    )
                )

        graph.add_edge(edge.source, edge.target, branch=edge.branch)

    if issues:
        return GraphValidationResult(issues=issues, topological_order=[], graph=graph)

    if not nx.is_directed_acyclic_graph(graph):
        issues.append(
            ValidationIssue(
                code="cyclic_graph",
                path="edges",
                message="Workflow graph contains a cycle; workflows must be acyclic.",
            )
        )
        return GraphValidationResult(issues=issues, topological_order=[], graph=graph)

    # Reject multi-parent joins in Phase 3 to keep branch & reference semantics unambiguous
    for node_id in graph.nodes:
        if graph.in_degree(node_id) > 1:
            issues.append(
                ValidationIssue(
                    code="unsupported_join",
                    path=f"nodes.{node_id}",
                    message=(
                        f"Node '{node_id}' has multiple incoming edges; "
                        "DAG joins are not supported in Phase 3."
                    ),
                )
            )

    if len(workflow.nodes) > 1 and not nx.is_weakly_connected(graph):
        issues.append(
            ValidationIssue(
                code="orphaned_nodes",
                path="nodes",
                message="All nodes in a multi-node workflow must be connected.",
            )
        )

    for node in workflow.nodes:
        if isinstance(node, ConditionNode) and graph.out_degree(node.id) == 0:
            issues.append(
                ValidationIssue(
                    code="dangling_condition",
                    path=f"nodes.{node.id}",
                    message=(
                        f"Condition node '{node.id}' must have at least one outgoing branch."
                    ),
                )
            )

    depth = nx.dag_longest_path_length(graph) + 1 if graph.number_of_nodes() > 0 else 0
    if depth > max_depth:
        issues.append(
            ValidationIssue(
                code="max_depth_exceeded",
                path="edges",
                message=f"Workflow depth ({depth}) exceeds maximum allowed ({max_depth}).",
            )
        )

    topo_order = list(nx.lexicographical_topological_sort(graph)) if not issues else []
    return GraphValidationResult(
        issues=issues,
        topological_order=topo_order,
        graph=graph,
    )
