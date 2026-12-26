"""Isolated per-run execution context."""

import asyncio
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from app.models.workflow import StepRunStatus
from app.schemas.workflow_spec import WorkflowDefinition


class ExecutionContext:
    """Isolated runtime state for a single workflow run."""

    def __init__(
        self,
        *,
        run_id: uuid.UUID,
        workflow_id: uuid.UUID,
        workflow_version_id: uuid.UUID,
        definition: WorkflowDefinition,
        approved_capabilities: set[str],
        approved_destinations: dict[str, str],
        max_duration_seconds: float,
        max_retained_output_bytes: int,
        cancellation_event: asyncio.Event | None = None,
    ) -> None:
        self.run_id = run_id
        self.workflow_id = workflow_id
        self.workflow_version_id = workflow_version_id
        self.definition = definition
        self.approved_capabilities = frozenset(approved_capabilities)
        self.approved_destinations = dict(approved_destinations)
        self.max_retained_output_bytes = max_retained_output_bytes
        self.cancellation_event = cancellation_event or asyncio.Event()
        self.started_at = datetime.now(UTC)
        self._start_monotonic = time.monotonic()
        self._deadline_monotonic = self._start_monotonic + max_duration_seconds

        self._node_statuses: dict[str, StepRunStatus] = {
            node.id: StepRunStatus.PENDING for node in definition.nodes
        }
        self._node_outputs: dict[str, dict[str, Any]] = {}
        self._branch_decisions: dict[str, bool] = {}
        self._retained_bytes: int = 0

    def get_output(self, node_id: str) -> dict[str, Any] | None:
        """Return validated output dictionary for a completed node, if present."""
        return self._node_outputs.get(node_id)

    def set_output(self, node_id: str, output: dict[str, Any]) -> None:
        """Store validated node output while respecting retained run output bounds."""
        serialized = json.dumps(output, default=str).encode("utf-8")
        if self._retained_bytes + len(serialized) > self.max_retained_output_bytes:
            raise ValueError(
                f"Retained workflow run output exceeds {self.max_retained_output_bytes} bytes."
            )
        self._node_outputs[node_id] = output
        self._retained_bytes += len(serialized)

    def get_node_status(self, node_id: str) -> StepRunStatus:
        """Return current StepRunStatus for node_id."""
        return self._node_statuses[node_id]

    def set_node_status(self, node_id: str, status: StepRunStatus) -> None:
        """Update StepRunStatus for node_id."""
        self._node_statuses[node_id] = status

    def set_branch_decision(self, node_id: str, outcome: bool) -> None:
        """Record boolean branch decision for a condition node."""
        self._branch_decisions[node_id] = outcome

    def get_branch_decision(self, node_id: str) -> bool | None:
        """Return recorded boolean branch decision for a condition node."""
        return self._branch_decisions.get(node_id)

    def is_cancelled(self) -> bool:
        """Return True if cooperative cancellation has been requested."""
        return self.cancellation_event.is_set()

    def remaining_seconds(self) -> float:
        """Return remaining workflow execution budget in seconds."""
        return max(0.0, self._deadline_monotonic - time.monotonic())

    def is_timed_out(self) -> bool:
        """Return True if total workflow execution budget is exhausted."""
        return time.monotonic() >= self._deadline_monotonic
