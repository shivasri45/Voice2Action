# Voice2Action — Deterministic Workflow Execution Engine (Phase 5)

## Core Principle

The LLM compiles user intent into a validated `WorkflowDefinition` (`app/compiler/`). The execution engine (`app/engine/`) performs **deterministic sequential orchestration** over the validated DAG—the LLM is never asked to choose the next node at runtime, and is invoked only when executing registered AI tools such as `ai.summarize`.

## Execution Pipeline

1. **Resolve Immutable Version**: Load the exact `WorkflowVersion` and verify it is not archived.
2. **Preflight Validation (`app/engine/preflight.py`)**: Verify `WorkflowDefinition` schema/DAG/reference validity, registered tool handlers, integration configuration/verification, static parameters, and backend `WorkflowVersionApproval` bound to that exact `workflow_version_id`.
3. **Run Creation (`POST /api/v1/workflows/{workflow_id}/runs`)**: Enforce idempotency key uniqueness `(workflow_id, idempotency_key)` with request-hash conflict detection, persist `WorkflowRun(status="pending")`, and dispatch to `LocalExecutionManager` (`202 Accepted`).
4. **Deterministic Graph Runtime (`app/engine/graph_runtime.py`)**: Iterate `nx.lexicographical_topological_sort(graph)`, preserving Phase 3's single-parent branch semantics (multi-parent joins remain rejected).
5. **Reference Resolution (`app/engine/reference_resolver.py`)**: Resolve `NodeOutputRef(node_id, path)` strictly against succeeded upstream outputs (no `eval`/`exec`, no Python attribute traversal).
6. **Condition Evaluation (`app/engine/condition_evaluator.py`)**: Evaluate `ConditionExpression` via explicit operator dispatch (`eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `contains`, `not_contains`, `in`, `not_in`, `exists`, `not_exists`, `is_empty`, `is_not_empty`) with strict type checks and truncated-count partial-data safety. Inactive branches are marked `skipped`.
7. **Tool Invocation (`ToolRegistry.invoke`)**: All actions execute through `ToolRegistry` with backend-constructed `ToolExecutionContext` and single-use `ConfirmationManager` tokens for approved `external_write` tools.
8. **Bounded Retries, Timeouts & Cancellation**: Read-only/AI steps retry transient failures up to `min(node.retry.max_attempts, engine_max_node_attempts)` with exponential backoff + jitter. External writes (`telegram.send_message`) never auto-retry on timeout and preserve `indeterminate` status. Cooperative cancellation halts between steps and marks remaining nodes `cancelled`.

## Approval & Idempotency Limitations

- **Single-User Prototype**: Approvals (`WorkflowVersionApproval`) are bound to immutable `workflow_version_id`, required tools/capabilities, and approved destinations, but do not replace production authentication/RBAC.
- **External Side Effects**: Application-level idempotency keys prevent duplicate manual run creation, but cannot guarantee exactly-once Telegram delivery if a provider request times out (`indeterminate`).
- **In-Process Runtime**: `LocalExecutionManager` runs in a single FastAPI process (`uvicorn --workers 1`). Durable scheduling (APScheduler) and crash/restart recovery are deferred to Phase 6.

## API Endpoints

- `POST /api/v1/workflows/{workflow_id}/approve`
- `GET /api/v1/workflows/{workflow_id}/preflight`
- `POST /api/v1/workflows/{workflow_id}/runs` (`202 Accepted`)
- `GET /api/v1/workflows/{workflow_id}/runs`
- `GET /api/v1/runs/{run_id}`
- `GET /api/v1/runs/{run_id}/steps`
- `POST /api/v1/runs/{run_id}/cancel`
