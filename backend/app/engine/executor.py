"""Deterministic sequential DAG workflow executor."""

import asyncio
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.engine.cancellation import CancellationRegistry
from app.engine.condition_evaluator import evaluate_condition
from app.engine.context import ExecutionContext
from app.engine.exceptions import (
    ConditionEvaluationError,
    ReferenceResolutionError,
)
from app.engine.graph_runtime import GraphRuntime
from app.engine.reference_resolver import resolve_params
from app.engine.retry_policy import compute_backoff_seconds, should_retry_step
from app.engine.state import validate_run_transition, validate_step_transition
from app.models.workflow import (
    StepRun,
    StepRunStatus,
    WorkflowRun,
    WorkflowRunStatus,
    WorkflowVersion,
    WorkflowVersionApproval,
)
from app.schemas.workflow_spec import ActionNode, ConditionNode, WorkflowDefinition
from app.tools.context import ToolExecutionContext
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolResult, ToolSideEffect

logger = get_logger(__name__)

_SENSITIVE_LOG_KEYS = frozenset(
    {"token", "api_key", "secret", "password", "authorization", "bearer_token"}
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _sanitize_metadata(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: (
                "[REDACTED]"
                if str(k).lower() in _SENSITIVE_LOG_KEYS
                else _sanitize_metadata(v)
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_sanitize_metadata(item) for item in value]
    return value


class WorkflowExecutor:
    """Executes a single approved immutable workflow version deterministically."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        registry: ToolRegistry,
        settings: Settings,
        cancellation_registry: CancellationRegistry,
        verified_integrations: dict[str, bool] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._registry = registry
        self._settings = settings
        self._cancellations = cancellation_registry
        self._verified_integrations = verified_integrations

    async def execute_run(self, run_id: uuid.UUID) -> None:
        """Load run, transition to running, execute DAG sequentially, and persist outcome."""
        cancel_event = self._cancellations.register(run_id)
        try:
            with self._session_factory() as db:
                run = db.get(WorkflowRun, run_id)
                if run is None:
                    logger.error(
                        "WorkflowRun not found for execution",
                        extra={"extra_data": {"run_id": str(run_id)}},
                    )
                    return

                if run.cancellation_requested_at is not None:
                    cancel_event.set()
                    validate_run_transition(
                        WorkflowRunStatus(run.status), WorkflowRunStatus.CANCELLED
                    )
                    run.status = WorkflowRunStatus.CANCELLED.value
                    run.completed_at = _utc_now()
                    run.error_message = "Run cancelled before execution started."
                    db.commit()
                    return

                version = db.get(WorkflowVersion, run.workflow_version_id)
                approval = (
                    db.get(WorkflowVersionApproval, run.approval_id)
                    if run.approval_id is not None
                    else None
                )
                if version is None or approval is None or approval.revoked_at is not None:
                    validate_run_transition(
                        WorkflowRunStatus(run.status), WorkflowRunStatus.FAILED
                    )
                    run.status = WorkflowRunStatus.FAILED.value
                    run.completed_at = _utc_now()
                    run.error_message = "Workflow version or approval is missing or revoked."
                    db.commit()
                    return

                definition = WorkflowDefinition.model_validate(version.definition)
                validate_run_transition(
                    WorkflowRunStatus(run.status), WorkflowRunStatus.RUNNING
                )
                run.status = WorkflowRunStatus.RUNNING.value
                run.started_at = _utc_now()
                db.commit()

                context = ExecutionContext(
                    run_id=run.id,
                    workflow_id=run.workflow_id,
                    workflow_version_id=run.workflow_version_id,
                    definition=definition,
                    approved_capabilities=set(approval.approved_capabilities),
                    approved_destinations=dict(approval.approved_destinations),
                    max_duration_seconds=self._settings.engine_max_workflow_duration_seconds,
                    max_retained_output_bytes=self._settings.engine_max_retained_output_bytes,
                    cancellation_event=cancel_event,
                )

            await self._run_dag(context)
        except Exception as exc:
            logger.exception(
                "Unexpected error during workflow run execution",
                extra={"extra_data": {"run_id": str(run_id)}},
            )
            self._finalize_run(
                run_id=run_id,
                target_status=WorkflowRunStatus.FAILED,
                error_message=f"Unexpected execution failure: {exc}",
            )
        finally:
            self._cancellations.unregister(run_id)

    async def _run_dag(self, context: ExecutionContext) -> None:
        graph_runtime = GraphRuntime(
            context.definition,
            max_depth=self._settings.compiler_max_depth,
        )

        final_status = WorkflowRunStatus.SUCCEEDED
        final_error: str | None = None

        for node_id in graph_runtime.topological_order:
            if context.is_cancelled():
                self._mark_remaining_nodes(
                    context=context,
                    order=graph_runtime.topological_order,
                    status=StepRunStatus.CANCELLED,
                    reason="workflow_cancelled",
                )
                final_status = WorkflowRunStatus.CANCELLED
                final_error = "Workflow run cancelled cooperatively."
                break

            if context.is_timed_out():
                self._mark_remaining_nodes(
                    context=context,
                    order=graph_runtime.topological_order,
                    status=StepRunStatus.SKIPPED,
                    reason="workflow_timeout",
                )
                final_status = WorkflowRunStatus.FAILED
                final_error = "Workflow run exceeded maximum allowed duration."
                break

            if graph_runtime.is_branch_inactive(node_id, context):
                self._persist_terminal_step(
                    run_id=context.run_id,
                    node_id=node_id,
                    tool_id=None,
                    status=StepRunStatus.SKIPPED,
                    output_metadata={"skipped_reason": "inactive_branch"},
                )
                context.set_node_status(node_id, StepRunStatus.SKIPPED)
                continue

            if not graph_runtime.is_node_eligible(node_id, context):
                self._persist_terminal_step(
                    run_id=context.run_id,
                    node_id=node_id,
                    tool_id=None,
                    status=StepRunStatus.SKIPPED,
                    output_metadata={"skipped_reason": "dependency_not_satisfied"},
                )
                context.set_node_status(node_id, StepRunStatus.SKIPPED)
                continue

            node = graph_runtime.node_map[node_id]
            if isinstance(node, ConditionNode):
                ok, err = self._execute_condition_node(node, context)
                if not ok:
                    self._mark_remaining_nodes(
                        context=context,
                        order=graph_runtime.topological_order,
                        status=StepRunStatus.SKIPPED,
                        reason="condition_evaluation_failed",
                    )
                    final_status = WorkflowRunStatus.FAILED
                    final_error = err
                    break
            elif isinstance(node, ActionNode):
                step_status, err = await self._execute_action_node(node, context)
                if step_status == StepRunStatus.INDETERMINATE:
                    self._mark_remaining_nodes(
                        context=context,
                        order=graph_runtime.topological_order,
                        status=StepRunStatus.SKIPPED,
                        reason="indeterminate_upstream",
                    )
                    final_status = WorkflowRunStatus.INDETERMINATE
                    final_error = err
                    break
                if step_status == StepRunStatus.CANCELLED:
                    self._mark_remaining_nodes(
                        context=context,
                        order=graph_runtime.topological_order,
                        status=StepRunStatus.CANCELLED,
                        reason="workflow_cancelled",
                    )
                    final_status = WorkflowRunStatus.CANCELLED
                    final_error = err or "Workflow run cancelled."
                    break
                if step_status != StepRunStatus.SUCCEEDED:
                    self._mark_remaining_nodes(
                        context=context,
                        order=graph_runtime.topological_order,
                        status=StepRunStatus.SKIPPED,
                        reason="upstream_failure",
                    )
                    final_status = WorkflowRunStatus.FAILED
                    final_error = err
                    break

        self._finalize_run(
            run_id=context.run_id,
            target_status=final_status,
            error_message=final_error,
            execution_metadata={
                "node_statuses": {
                    nid: context.get_node_status(nid).value
                    for nid in graph_runtime.topological_order
                },
                "duration_ms": int(
                    (_utc_now() - context.started_at).total_seconds() * 1000
                ),
            },
        )

    def _execute_condition_node(
        self, node: ConditionNode, context: ExecutionContext
    ) -> tuple[bool, str | None]:
        started = _utc_now()
        t0 = time.monotonic()
        with self._session_factory() as db:
            step = StepRun(
                workflow_run_id=context.run_id,
                node_id=node.id,
                tool_id=None,
                status=StepRunStatus.RUNNING.value,
                attempt_number=1,
                started_at=started,
                input_metadata=node.condition.model_dump(mode="json"),
            )
            db.add(step)
            db.commit()
            step_id = step.id

        try:
            decision, details = evaluate_condition(node.condition, context)
            duration_ms = int((time.monotonic() - t0) * 1000)
            context.set_branch_decision(node.id, decision)
            context.set_output(node.id, details)
            context.set_node_status(node.id, StepRunStatus.SUCCEEDED)
            with self._session_factory() as db:
                step_row = db.get(StepRun, step_id)
                if step_row is not None:
                    validate_step_transition(
                        StepRunStatus(step_row.status), StepRunStatus.SUCCEEDED
                    )
                    step_row.status = StepRunStatus.SUCCEEDED.value
                    step_row.completed_at = _utc_now()
                    step_row.duration_ms = duration_ms
                    step_row.output_metadata = details
                    db.commit()
            return True, None
        except ConditionEvaluationError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            context.set_node_status(node.id, StepRunStatus.FAILED)
            with self._session_factory() as db:
                step_row = db.get(StepRun, step_id)
                if step_row is not None:
                    validate_step_transition(
                        StepRunStatus(step_row.status), StepRunStatus.FAILED
                    )
                    step_row.status = StepRunStatus.FAILED.value
                    step_row.completed_at = _utc_now()
                    step_row.duration_ms = duration_ms
                    step_row.error_category = exc.error_code
                    step_row.error_message = exc.message
                    db.commit()
            return False, exc.message

    async def _execute_action_node(
        self, node: ActionNode, context: ExecutionContext
    ) -> tuple[StepRunStatus, str | None]:
        definition = self._registry.get_definition(node.tool)
        if definition is None:
            msg = f"Tool '{node.tool}' is not registered."
            self._persist_terminal_step(
                run_id=context.run_id,
                node_id=node.id,
                tool_id=node.tool,
                status=StepRunStatus.FAILED,
                error_category="tool_not_found",
                error_message=msg,
            )
            context.set_node_status(node.id, StepRunStatus.FAILED)
            return StepRunStatus.FAILED, msg

        try:
            resolved_params = resolve_params(node.params, context)
        except ReferenceResolutionError as exc:
            self._persist_terminal_step(
                run_id=context.run_id,
                node_id=node.id,
                tool_id=node.tool,
                status=StepRunStatus.FAILED,
                error_category=exc.error_code,
                error_message=exc.message,
            )
            context.set_node_status(node.id, StepRunStatus.FAILED)
            return StepRunStatus.FAILED, exc.message

        # Revalidate destination restrictions immediately before side-effect execution
        if definition.side_effect == ToolSideEffect.EXTERNAL_WRITE:
            approved_dest = context.approved_destinations.get("telegram")
            requested_dest = resolved_params.get("chat_id") or approved_dest
            if not approved_dest or requested_dest != approved_dest:
                msg = "Destination outside approved workflow version scope."
                self._persist_terminal_step(
                    run_id=context.run_id,
                    node_id=node.id,
                    tool_id=node.tool,
                    status=StepRunStatus.FAILED,
                    error_category="destination_not_approved",
                    error_message=msg,
                )
                context.set_node_status(node.id, StepRunStatus.FAILED)
                return StepRunStatus.FAILED, msg

        max_attempts = min(
            node.retry.max_attempts,
            self._settings.engine_max_node_attempts,
        )
        if definition.side_effect == ToolSideEffect.EXTERNAL_WRITE:
            max_attempts = 1

        last_error: str | None = None
        for attempt in range(1, max_attempts + 1):
            if context.is_cancelled():
                context.set_node_status(node.id, StepRunStatus.CANCELLED)
                return StepRunStatus.CANCELLED, "Cancelled before step attempt."

            started = _utc_now()
            t0 = time.monotonic()
            with self._session_factory() as db:
                step = StepRun(
                    workflow_run_id=context.run_id,
                    node_id=node.id,
                    tool_id=node.tool,
                    status=StepRunStatus.RUNNING.value,
                    attempt_number=attempt,
                    started_at=started,
                    input_metadata=_sanitize_metadata(resolved_params),
                )
                db.add(step)
                db.commit()
                step_id = step.id

            confirmation_token: str | None = None
            if definition.requires_confirmation:
                dest = context.approved_destinations.get("telegram", "")
                validated = definition.input_model.model_validate(resolved_params)
                confirmation_token, _ = self._registry.confirmations.issue(
                    tool_id=node.tool,
                    destination=dest,
                    params=validated.model_dump(mode="json", exclude_none=True),
                )

            tool_ctx = ToolExecutionContext(
                request_id=f"run-{context.run_id}",
                workflow_id=context.workflow_id,
                run_id=context.run_id,
                node_id=node.id,
                authorized_capabilities=set(context.approved_capabilities),
                execution_mode="workflow",
                approved_destinations=dict(context.approved_destinations),
                confirmation_token=confirmation_token,
            )

            node_timeout = min(
                float(node.timeout_seconds),
                self._settings.engine_max_node_duration_seconds,
                max(0.5, context.remaining_seconds()),
            )
            try:
                result: ToolResult = await asyncio.wait_for(
                    self._registry.invoke(
                        tool_id=node.tool,
                        params=resolved_params,
                        context=tool_ctx,
                        settings=self._settings,
                        verified_integrations=self._verified_integrations,
                    ),
                    timeout=node_timeout,
                )
            except asyncio.CancelledError:
                duration_ms = int((time.monotonic() - t0) * 1000)
                target = (
                    StepRunStatus.INDETERMINATE
                    if definition.side_effect == ToolSideEffect.EXTERNAL_WRITE
                    else StepRunStatus.CANCELLED
                )
                self._complete_step_attempt(
                    step_id=step_id,
                    status=target,
                    duration_ms=duration_ms,
                    error_category="cancelled",
                    error_message="Step interrupted by cancellation.",
                )
                context.set_node_status(node.id, target)
                return target, "Step interrupted by cancellation."
            except TimeoutError:
                duration_ms = int((time.monotonic() - t0) * 1000)
                target = (
                    StepRunStatus.INDETERMINATE
                    if definition.side_effect == ToolSideEffect.EXTERNAL_WRITE
                    else StepRunStatus.FAILED
                )
                msg = f"Node '{node.id}' timed out after {node_timeout:.1f}s."
                self._complete_step_attempt(
                    step_id=step_id,
                    status=target,
                    duration_ms=duration_ms,
                    error_category="node_timeout",
                    error_message=msg,
                )
                if target == StepRunStatus.INDETERMINATE:
                    context.set_node_status(node.id, StepRunStatus.INDETERMINATE)
                    return StepRunStatus.INDETERMINATE, msg
                last_error = msg
                if should_retry_step(
                    definition=definition,
                    attempt=attempt,
                    max_attempts=max_attempts,
                    result_status="failed",
                    error_code="node_timeout",
                    remaining_workflow_seconds=context.remaining_seconds(),
                    cancelled=context.is_cancelled(),
                ):
                    await asyncio.sleep(
                        compute_backoff_seconds(node.retry.backoff_seconds, attempt)
                    )
                    continue
                context.set_node_status(node.id, StepRunStatus.FAILED)
                return StepRunStatus.FAILED, msg

            duration_ms = int((time.monotonic() - t0) * 1000)
            if result.status == "succeeded":
                output_dict = result.output or {}
                context.set_output(node.id, output_dict)
                context.set_node_status(node.id, StepRunStatus.SUCCEEDED)
                self._complete_step_attempt(
                    step_id=step_id,
                    status=StepRunStatus.SUCCEEDED,
                    duration_ms=duration_ms,
                    output_metadata=output_dict,
                    provider_request_id=result.metadata.provider_request_id,
                )
                return StepRunStatus.SUCCEEDED, None

            if result.status == "indeterminate":
                err_msg = (
                    result.error.message
                    if result.error
                    else "Indeterminate external side effect."
                )
                err_code = result.error.code if result.error else "indeterminate"
                self._complete_step_attempt(
                    step_id=step_id,
                    status=StepRunStatus.INDETERMINATE,
                    duration_ms=duration_ms,
                    error_category=err_code,
                    error_message=err_msg,
                    provider_request_id=result.metadata.provider_request_id,
                )
                context.set_node_status(node.id, StepRunStatus.INDETERMINATE)
                return StepRunStatus.INDETERMINATE, err_msg

            err_msg = result.error.message if result.error else "Tool execution failed."
            err_code = result.error.code if result.error else "tool_failed"
            last_error = err_msg
            self._complete_step_attempt(
                step_id=step_id,
                status=StepRunStatus.FAILED,
                duration_ms=duration_ms,
                error_category=err_code,
                error_message=err_msg,
                provider_request_id=result.metadata.provider_request_id,
            )

            if should_retry_step(
                definition=definition,
                attempt=attempt,
                max_attempts=max_attempts,
                result_status="failed",
                error_code=err_code,
                remaining_workflow_seconds=context.remaining_seconds(),
                cancelled=context.is_cancelled(),
            ):
                delay = compute_backoff_seconds(node.retry.backoff_seconds, attempt)
                if delay > 0:
                    await asyncio.sleep(delay)
                continue

            context.set_node_status(node.id, StepRunStatus.FAILED)
            return StepRunStatus.FAILED, err_msg

        context.set_node_status(node.id, StepRunStatus.FAILED)
        return StepRunStatus.FAILED, last_error or "Node execution failed."

    def _complete_step_attempt(
        self,
        *,
        step_id: uuid.UUID,
        status: StepRunStatus,
        duration_ms: int,
        output_metadata: dict[str, Any] | None = None,
        error_category: str | None = None,
        error_message: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        with self._session_factory() as db:
            step = db.get(StepRun, step_id)
            if step is None:
                return
            validate_step_transition(StepRunStatus(step.status), status)
            step.status = status.value
            step.completed_at = _utc_now()
            step.duration_ms = duration_ms
            step.output_metadata = output_metadata
            step.error_category = error_category
            step.error_message = error_message
            step.provider_request_id = provider_request_id
            db.commit()

    def _persist_terminal_step(
        self,
        *,
        run_id: uuid.UUID,
        node_id: str,
        tool_id: str | None,
        status: StepRunStatus,
        output_metadata: dict[str, Any] | None = None,
        error_category: str | None = None,
        error_message: str | None = None,
    ) -> None:
        now = _utc_now()
        with self._session_factory() as db:
            step = StepRun(
                workflow_run_id=run_id,
                node_id=node_id,
                tool_id=tool_id,
                status=status.value,
                attempt_number=1,
                started_at=now,
                completed_at=now,
                duration_ms=0,
                output_metadata=output_metadata,
                error_category=error_category,
                error_message=error_message,
            )
            db.add(step)
            db.commit()

    def _mark_remaining_nodes(
        self,
        *,
        context: ExecutionContext,
        order: list[str],
        status: StepRunStatus,
        reason: str,
    ) -> None:
        for nid in order:
            if context.get_node_status(nid) == StepRunStatus.PENDING:
                self._persist_terminal_step(
                    run_id=context.run_id,
                    node_id=nid,
                    tool_id=None,
                    status=status,
                    output_metadata={"skipped_reason": reason},
                )
                context.set_node_status(nid, status)

    def _finalize_run(
        self,
        *,
        run_id: uuid.UUID,
        target_status: WorkflowRunStatus,
        error_message: str | None = None,
        execution_metadata: dict[str, Any] | None = None,
    ) -> None:
        with self._session_factory() as db:
            run = db.get(WorkflowRun, run_id)
            if run is None:
                return
            current = WorkflowRunStatus(run.status)
            if current in {
                WorkflowRunStatus.SUCCEEDED,
                WorkflowRunStatus.FAILED,
                WorkflowRunStatus.CANCELLED,
                WorkflowRunStatus.INDETERMINATE,
            }:
                return
            validate_run_transition(current, target_status)
            run.status = target_status.value
            run.completed_at = _utc_now()
            run.error_message = error_message
            if execution_metadata is not None:
                run.execution_metadata = execution_metadata
            db.commit()
