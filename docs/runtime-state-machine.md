# Voice2Action — Runtime State Machine (Phase 5)

## WorkflowRun States

- `pending`: Run accepted and queued for local execution.
- `running`: Executor has acquired the run and is traversing the DAG.
- `succeeded`: All eligible nodes succeeded (inactive conditional branches may be `skipped`).
- `failed`: A node failed after exhausting permitted retries, or a condition/reference/timeout error occurred.
- `cancelled`: Cooperative cancellation halted execution.
- `indeterminate`: An external write (`external_write`) timed out or failed ambiguously; requires human review before any manual retry.

### Valid WorkflowRun Transitions (`app/engine/state.py`)

```text
pending       -> running | failed | cancelled
running       -> succeeded | failed | cancelled | indeterminate
succeeded     -> (terminal)
failed        -> (terminal)
cancelled     -> (terminal)
indeterminate -> (terminal)
```

## StepRun States

- `pending`, `running`, `succeeded`, `failed`, `skipped`, `cancelled`, `indeterminate`.
- Each attempt is persisted with `(workflow_run_id, node_id, attempt_number)` uniqueness (`uq_step_runs_run_node_attempt`), preserving full retry history.

### Valid StepRun Transitions (`app/engine/state.py`)

```text
pending       -> running | skipped | cancelled | failed
running       -> succeeded | failed | cancelled | indeterminate
succeeded     -> (terminal)
failed        -> (terminal)
skipped       -> (terminal)
cancelled     -> (terminal)
indeterminate -> (terminal)
```
