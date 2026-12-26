# Voice2Action — Workflow Specification (`schema_version: "1.0"`)

## Overview

A Voice2Action workflow is a declarative, provider-independent Directed Acyclic Graph (DAG) validated by Pydantic v2 (`app/schemas/workflow_spec.py`). No `eval()`, `exec()`, or arbitrary code execution is permitted.

## Top-Level Schema (`WorkflowDefinition`)

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `schema_version` | `"1.0"` | Yes | Specification version. |
| `version` | `int >= 1` | No (default `1`) | Server-managed immutable version number. |
| `name` | `string` (1..200) | Yes | Human-readable workflow name. |
| `description` | `string` (<=2000) | No | Optional workflow description. |
| `trigger` | `TriggerSpec` | Yes | Discriminated union on `type` (`manual` or `schedule`). |
| `nodes` | `list[WorkflowNode]` | Yes (1..100) | Action and condition nodes. |
| `edges` | `list[WorkflowEdge]` | No (0..500) | Directed dependencies between nodes. |

Unexpected fields are rejected (`extra="forbid"`).

## Triggers (`TriggerSpec`)

- **ManualTrigger**: `{"type": "manual"}`
- **ScheduledTrigger**: `{"type": "schedule", "cron": "<5-field cron>", "timezone": "<IANA timezone>"}`
  - `timezone` is validated via Python `zoneinfo.ZoneInfo` (e.g., `"UTC"`, `"Asia/Kolkata"`).

## Nodes (`WorkflowNode`)

Discriminated union on `type`:

### ActionNode (`type: "action"`)

- `id`: Unique identifier matching `^[a-zA-Z0-9_-]{1,64}$`.
- `name`: Optional display label.
- `tool`: Namespaced tool identifier matching `^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$` (e.g., `github.list_open_issues`).
- `params`: Structured JSON dictionary. Embedded credential keys (`api_key`, `secret`, `password`, `token`, etc.) are rejected.
- `timeout_seconds`: `1..300` (default `30`).
- `retry`: `{"max_attempts": 1..5, "backoff_seconds": 0.0..60.0}`.

### ConditionNode (`type: "condition"`)

- `id`: Unique node identifier.
- `condition`: `{"left": <operand>, "operator": <op>, "right": <operand | null>}`.
- Allowed operators: `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `contains`, `not_contains`, `in`, `not_in`, `exists`, `not_exists`, `is_empty`, `is_not_empty`.
- Unary operators (`exists`, `not_exists`, `is_empty`, `is_not_empty`) forbid `right`; binary operators require `right`.

## Output References (`NodeOutputRef`)

Upstream outputs are referenced declaratively:

```json
{"node_id": "fetch_issues", "path": "count"}
```

- **Structural validation (Phase 1)**: `node_id` must exist and must be a strict ancestor of the referencing node in the DAG. Self-references and forward/unrelated references are rejected at validation time.
- **Missing runtime output (Phase 2+)**: A structurally valid `NodeOutputRef` whose `path` is absent in runtime output will be handled at execution time, distinct from invalid structural references.

## Edges & DAG Validation Rules

- `source` and `target` must reference existing node IDs.
- Self-loops (`source == target`) are rejected.
- Duplicate `(source, target, branch)` edges are rejected.
- Edges leaving a `condition` node must specify `branch` (`"true"` or `"false"`).
- Edges leaving an `action` node must not specify `branch`.
- Cycles are detected via Kahn's topological sort algorithm and rejected.


## Runtime Execution Semantics (Phase 5)

- **Sequential Topological Execution**: Nodes execute sequentially in `nx.lexicographical_topological_sort` order. Multi-parent joins remain prohibited.
- **Branching & Skipping**: Inactive conditional branches and their descendants are marked `skipped` (not `failed`).
- **Truncated Data Safety**: Conditions comparing `count` on a `truncated=True` tool output succeed only when logically certain (e.g., `count > 5` when `observed=50, truncated=True`) and fail safely otherwise.
