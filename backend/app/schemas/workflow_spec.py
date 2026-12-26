"""Versioned, provider-independent workflow specification schemas and DAG validator."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from enum import StrEnum
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator

NODE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
TOOL_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
OUTPUT_PATH_PATTERN = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)*$")
CRON_FIELD_PATTERN = re.compile(r"^(\S+\s+){4}\S+$")
FORBIDDEN_CREDENTIAL_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "secret",
        "client_secret",
        "password",
        "passwd",
        "private_key",
        "authorization",
        "bearer_token",
    }
)


class ConditionOperator(StrEnum):
    """Explicitly allowed condition operators (no arbitrary expression evaluation)."""

    EQ = "eq"
    NEQ = "neq"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    CONTAINS = "contains"
    NOT_CONTAINS = "not_contains"
    IN = "in"
    NOT_IN = "not_in"
    EXISTS = "exists"
    NOT_EXISTS = "not_exists"
    IS_EMPTY = "is_empty"
    IS_NOT_EMPTY = "is_not_empty"


_UNARY_OPERATORS = frozenset(
    {
        ConditionOperator.EXISTS,
        ConditionOperator.NOT_EXISTS,
        ConditionOperator.IS_EMPTY,
        ConditionOperator.IS_NOT_EMPTY,
    }
)


class NodeOutputRef(BaseModel):
    """Typed reference to an upstream node's runtime output field."""

    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    path: str = Field(..., pattern=OUTPUT_PATH_PATTERN.pattern)


ScalarValue = str | int | float | bool
ConditionOperand = NodeOutputRef | ScalarValue | list[ScalarValue]


class ConditionExpression(BaseModel):
    """Declarative condition evaluated safely without eval/exec."""

    model_config = ConfigDict(extra="forbid")

    left: ConditionOperand
    operator: ConditionOperator
    right: ConditionOperand | None = None

    @model_validator(mode="after")
    def validate_operands(self) -> ConditionExpression:
        if self.operator in _UNARY_OPERATORS:
            if self.right is not None:
                raise ValueError(
                    f"Operator '{self.operator.value}' does not accept a 'right' operand."
                )
        elif self.right is None:
            raise ValueError(f"Operator '{self.operator.value}' requires a 'right' operand.")
        return self


class RetryPolicy(BaseModel):
    """Bounded retry configuration for action nodes."""

    model_config = ConfigDict(extra="forbid")

    max_attempts: int = Field(default=1, ge=1, le=5)
    backoff_seconds: float = Field(default=1.0, ge=0.0, le=60.0)


class ManualTrigger(BaseModel):
    """Manual trigger configuration."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["manual"] = "manual"


class ScheduledTrigger(BaseModel):
    """Timezone-aware cron schedule trigger configuration."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["schedule"] = "schedule"
    cron: str = Field(..., min_length=9, max_length=100)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_schedule(self) -> ScheduledTrigger:
        if not CRON_FIELD_PATTERN.match(self.cron.strip()):
            raise ValueError("Cron expression must have exactly 5 whitespace-separated fields.")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: '{self.timezone}'.") from exc
        return self


TriggerSpec = Annotated[ManualTrigger | ScheduledTrigger, Field(discriminator="type")]


class ActionNode(BaseModel):
    """Executable tool invocation node."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    type: Literal["action"] = "action"
    name: str | None = Field(default=None, max_length=120)
    tool: str = Field(..., pattern=TOOL_NAME_PATTERN.pattern)
    params: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    retry: RetryPolicy = Field(default_factory=RetryPolicy)


class ConditionNode(BaseModel):
    """Branching condition node."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    type: Literal["condition"] = "condition"
    name: str | None = Field(default=None, max_length=120)
    condition: ConditionExpression


WorkflowNode = Annotated[ActionNode | ConditionNode, Field(discriminator="type")]


class WorkflowEdge(BaseModel):
    """Directed dependency edge between two workflow nodes."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    target: str = Field(..., pattern=NODE_ID_PATTERN.pattern)
    branch: Literal["true", "false"] | None = None


def _find_forbidden_credential_keys(value: Any, prefix: str = "") -> list[str]:
    """Return paths of any credential-like keys embedded inside params."""
    hits: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            key_str = str(key)
            path = f"{prefix}.{key_str}" if prefix else key_str
            if key_str.lower() in FORBIDDEN_CREDENTIAL_KEYS:
                hits.append(path)
            hits.extend(_find_forbidden_credential_keys(nested, path))
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            hits.extend(_find_forbidden_credential_keys(item, f"{prefix}[{idx}]"))
    return hits


def _extract_output_refs_from_value(value: Any) -> list[NodeOutputRef]:
    """Extract NodeOutputRef instances or dict-encoded output refs from params."""
    refs: list[NodeOutputRef] = []
    if isinstance(value, NodeOutputRef):
        refs.append(value)
    elif isinstance(value, dict):
        if (
            set(value.keys()) == {"node_id", "path"}
            and isinstance(value.get("node_id"), str)
            and isinstance(value.get("path"), str)
        ):
            refs.append(NodeOutputRef.model_validate(value))
        else:
            for nested in value.values():
                refs.extend(_extract_output_refs_from_value(nested))
    elif isinstance(value, list):
        for item in value:
            refs.extend(_extract_output_refs_from_value(item))
    return refs


class WorkflowDefinition(BaseModel):
    """Validated, provider-independent DAG workflow specification."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    version: int = Field(default=1, ge=1)
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    trigger: TriggerSpec
    nodes: list[WorkflowNode] = Field(..., min_length=1, max_length=100)
    edges: list[WorkflowEdge] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def validate_graph_and_references(self) -> WorkflowDefinition:
        """Validate node uniqueness, edge endpoints, acyclicity, and upstream refs."""
        node_map: dict[str, WorkflowNode] = {}
        for node in self.nodes:
            if node.id in node_map:
                raise ValueError(f"Duplicate node ID: '{node.id}'.")
            node_map[node.id] = node

            if isinstance(node, ActionNode):
                bad_keys = _find_forbidden_credential_keys(node.params)
                if bad_keys:
                    raise ValueError(
                        "Workflow definitions must not embed credentials: "
                        f"forbidden parameter keys {bad_keys} in node '{node.id}'."
                    )

        adjacency: dict[str, list[str]] = defaultdict(list)
        reverse_adj: dict[str, list[str]] = defaultdict(list)
        in_degree: dict[str, int] = {node_id: 0 for node_id in node_map}
        seen_edges: set[tuple[str, str, str | None]] = set()

        for edge in self.edges:
            if edge.source not in node_map:
                raise ValueError(f"Edge references unknown source node '{edge.source}'.")
            if edge.target not in node_map:
                raise ValueError(f"Edge references unknown target node '{edge.target}'.")
            if edge.source == edge.target:
                raise ValueError(f"Self-loop detected on node '{edge.source}'.")

            edge_key = (edge.source, edge.target, edge.branch)
            if edge_key in seen_edges:
                raise ValueError(
                    f"Duplicate edge from '{edge.source}' to '{edge.target}' "
                    f"(branch={edge.branch})."
                )
            seen_edges.add(edge_key)

            source_node = node_map[edge.source]
            if isinstance(source_node, ConditionNode) and edge.branch is None:
                raise ValueError(
                    f"Edge from condition node '{edge.source}' to '{edge.target}' "
                    "must specify 'branch' ('true' or 'false')."
                )
            if isinstance(source_node, ActionNode) and edge.branch is not None:
                raise ValueError(
                    f"Edge from action node '{edge.source}' to '{edge.target}' "
                    "must not specify 'branch'."
                )

            adjacency[edge.source].append(edge.target)
            reverse_adj[edge.target].append(edge.source)
            in_degree[edge.target] += 1

        # Kahn's algorithm for cycle detection
        queue: deque[str] = deque(node_id for node_id, deg in in_degree.items() if deg == 0)
        visited_count = 0
        while queue:
            current = queue.popleft()
            visited_count += 1
            for neighbor in adjacency[current]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        if visited_count != len(node_map):
            raise ValueError("Workflow graph contains a cycle; workflows must be a DAG.")

        # Validate that every NodeOutputRef points to a valid ancestor node
        ancestors_cache: dict[str, set[str]] = {}

        def get_ancestors(node_id: str) -> set[str]:
            if node_id in ancestors_cache:
                return ancestors_cache[node_id]
            ancestors: set[str] = set()
            stack = list(reverse_adj[node_id])
            while stack:
                parent = stack.pop()
                if parent not in ancestors:
                    ancestors.add(parent)
                    stack.extend(reverse_adj[parent])
            ancestors_cache[node_id] = ancestors
            return ancestors

        for node in self.nodes:
            refs: list[NodeOutputRef] = []
            if isinstance(node, ActionNode):
                refs.extend(_extract_output_refs_from_value(node.params))
            elif isinstance(node, ConditionNode):
                if isinstance(node.condition.left, NodeOutputRef):
                    refs.append(node.condition.left)
                if isinstance(node.condition.right, NodeOutputRef):
                    refs.append(node.condition.right)

            valid_ancestors = get_ancestors(node.id)
            for ref in refs:
                if ref.node_id not in node_map:
                    raise ValueError(
                        f"Node '{node.id}' references unknown node '{ref.node_id}'."
                    )
                if ref.node_id == node.id:
                    raise ValueError(f"Node '{node.id}' cannot reference its own output.")
                if ref.node_id not in valid_ancestors:
                    raise ValueError(
                        f"Node '{node.id}' references '{ref.node_id}', which is not "
                        "an upstream dependency in the workflow DAG."
                    )

        return self
