# Voice2Action — Side-Effect-Free Workflow Simulation (Phase 7)

## Overview

`app/engine/simulator.py` provides deterministic **offline simulation** (`mode="offline_simulation"`) without requiring integration credentials, making network calls, creating `WorkflowRun` records, or sending Telegram messages.

## Shared Orchestration & Hard Boundary

- Reuses `GraphRuntime`, `ExecutionContext`, `resolve_params`, `evaluate_condition`, and `ToolDefinition.input_model` / `output_model`.
- Never invokes registered `external_write` handlers; `telegram.send_message` returns a clearly labeled proposed action record (`executed: false`).
- All scenario overrides (`node_outputs`) are validated against each tool's registered `output_model`.

## APIs

- `POST /api/v1/workflows/{workflow_id}/simulate`
- `POST /api/v1/workflows/{workflow_id}/scenarios/compare` (up to 10 scenarios)
