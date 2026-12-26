"""Deterministic DAG graph runtime preserving Phase 3 branch and join semantics."""

from dataclasses import dataclass

import networkx as nx

from app.compiler.graph_validator import validate_workflow_graph
from app.engine.context import ExecutionContext
from app.engine.exceptions import EngineError
from app.models.workflow import StepRunStatus
from app.schemas.workflow_spec import WorkflowDefinition, WorkflowNode


@dataclass(frozen=True)
class IncomingEdge:
    """Single incoming edge metadata (Phase 3 prohibits multi-parent joins)."""

    source: str
    branch: str | None


class GraphRuntime:
    """Deterministic sequential DAG scheduler over a validated WorkflowDefinition."""

    def __init__(self, definition: WorkflowDefinition, *, max_depth: int = 12) -> None:
        validation = validate_workflow_graph(definition, max_depth=max_depth)
        if validation.issues:
            messages = "; ".join(issue.message for issue in validation.issues)
            raise EngineError(
                f"Workflow graph failed validation: {messages}",
                details={"issues": [i.model_dump() for i in validation.issues]},
            )
        self.definition = definition
        self.graph: nx.DiGraph = validation.graph
        self.topological_order: list[str] = validation.topological_order
        self.node_map: dict[str, WorkflowNode] = {n.id: n for n in definition.nodes}
        self._incoming: dict[str, IncomingEdge | None] = {n.id: None for n in definition.nodes}
        for edge in definition.edges:
            self._incoming[edge.target] = IncomingEdge(source=edge.source, branch=edge.branch)

    def incoming_edge(self, node_id: str) -> IncomingEdge | None:
        """Return the incoming edge for node_id, or None for root nodes."""
        return self._incoming.get(node_id)

    def is_branch_inactive(self, node_id: str, context: ExecutionContext) -> bool:
        """Return True if node_id sits on an inactive conditional branch or skipped parent."""
        inc = self._incoming.get(node_id)
        if inc is None:
            return False

        parent_status = context.get_node_status(inc.source)
        if parent_status == StepRunStatus.SKIPPED:
            return True

        if parent_status == StepRunStatus.SUCCEEDED and inc.branch is not None:
            decision = context.get_branch_decision(inc.source)
            if decision is None:
                return True
            expected_branch = "true" if decision else "false"
            return inc.branch != expected_branch

        return False

    def is_node_eligible(self, node_id: str, context: ExecutionContext) -> bool:
        """Return True if node_id is pending and its parent succeeded on active branch."""
        if context.get_node_status(node_id) != StepRunStatus.PENDING:
            return False
        inc = self._incoming.get(node_id)
        if inc is None:
            return True
        if context.get_node_status(inc.source) != StepRunStatus.SUCCEEDED:
            return False
        return not self.is_branch_inactive(node_id, context)

    def descendants(self, node_id: str) -> list[str]:
        """Return descendants of node_id in deterministic topological order."""
        desc = nx.descendants(self.graph, node_id)
        return [nid for nid in self.topological_order if nid in desc]
