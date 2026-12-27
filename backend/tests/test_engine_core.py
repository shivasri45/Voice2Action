"""Unit tests for Phase 5 engine state, resolver, condition evaluator, and graph."""

import uuid

import pytest

from app.engine.condition_evaluator import evaluate_condition
from app.engine.context import ExecutionContext
from app.engine.exceptions import (
    ConditionEvaluationError,
    EngineError,
    InvalidStateTransitionError,
    ReferenceResolutionError,
)
from app.engine.graph_runtime import GraphRuntime
from app.engine.reference_resolver import resolve_params, resolve_reference
from app.engine.state import validate_run_transition, validate_step_transition
from app.models.workflow import StepRunStatus, WorkflowRunStatus
from app.schemas.workflow_spec import (
    ActionNode,
    ConditionExpression,
    ConditionNode,
    ConditionOperator,
    ManualTrigger,
    NodeOutputRef,
    WorkflowDefinition,
    WorkflowEdge,
)


def _dummy_context() -> ExecutionContext:
    definition = WorkflowDefinition(
        name="Test Workflow",
        trigger=ManualTrigger(),
        nodes=[
            ActionNode(id="fetch", tool="utility.current_datetime", params={"timezone": "UTC"}),
            ActionNode(
                id="report",
                tool="utility.create_text_report",
                params={"title": "T", "body": "B"},
            ),
        ],
        edges=[WorkflowEdge(source="fetch", target="report")],
    )
    return ExecutionContext(
        run_id=uuid.uuid4(),
        workflow_id=uuid.uuid4(),
        workflow_version_id=uuid.uuid4(),
        definition=definition,
        approved_capabilities={"utility.datetime.read", "utility.report.generate"},
        approved_destinations={},
        max_duration_seconds=30.0,
        max_retained_output_bytes=65536,
    )


def test_state_transitions_enforce_valid_paths() -> None:
    assert (
        validate_run_transition(WorkflowRunStatus.PENDING, WorkflowRunStatus.RUNNING)
        == WorkflowRunStatus.RUNNING
    )
    assert (
        validate_run_transition(WorkflowRunStatus.RUNNING, WorkflowRunStatus.INDETERMINATE)
        == WorkflowRunStatus.INDETERMINATE
    )
    with pytest.raises(InvalidStateTransitionError):
        validate_run_transition(WorkflowRunStatus.SUCCEEDED, WorkflowRunStatus.RUNNING)

    assert (
        validate_step_transition(StepRunStatus.PENDING, StepRunStatus.SKIPPED)
        == StepRunStatus.SKIPPED
    )
    with pytest.raises(InvalidStateTransitionError):
        validate_step_transition(StepRunStatus.FAILED, StepRunStatus.SUCCEEDED)


def test_reference_resolver_handles_nested_null_and_failures() -> None:
    ctx = _dummy_context()
    ctx.set_node_status("fetch", StepRunStatus.SUCCEEDED)
    ctx.set_output(
        "fetch",
        {
            "count": 8,
            "nested": {"flag": True, "nullable": None},
            "tags": ["bug", "urgent"],
        },
    )

    res = resolve_reference(NodeOutputRef(node_id="fetch", path="nested.flag"), ctx)
    assert res.value is True
    assert res.exists is True

    null_res = resolve_reference(NodeOutputRef(node_id="fetch", path="nested.nullable"), ctx)
    assert null_res.value is None
    assert null_res.exists is True

    resolved_params = resolve_params(
        {"x": {"node_id": "fetch", "path": "count"}, "static": "ok"},
        ctx,
    )
    assert resolved_params == {"x": 8, "static": "ok"}

    with pytest.raises(ReferenceResolutionError):
        resolve_reference(NodeOutputRef(node_id="fetch", path="missing_field"), ctx)

    ctx.set_node_status("report", StepRunStatus.SKIPPED)
    with pytest.raises(ReferenceResolutionError):
        resolve_reference(NodeOutputRef(node_id="report", path="title"), ctx)


def test_condition_evaluator_operators_and_truncated_safety() -> None:
    ctx = _dummy_context()
    ctx.set_node_status("fetch", StepRunStatus.SUCCEEDED)
    ctx.set_output(
        "fetch",
        {
            "count": 8,
            "truncated": False,
            "text": "critical login bug",
            "items": ["a", "b"],
            "empty_list": [],
            "maybe": None,
        },
    )

    assert (
        evaluate_condition(
            ConditionExpression(
                left=NodeOutputRef(node_id="fetch", path="count"),
                operator=ConditionOperator.GT,
                right=5,
            ),
            ctx,
        )[0]
        is True
    )

    assert (
        evaluate_condition(
            ConditionExpression(
                left=NodeOutputRef(node_id="fetch", path="text"),
                operator=ConditionOperator.CONTAINS,
                right="login",
            ),
            ctx,
        )[0]
        is True
    )

    assert (
        evaluate_condition(
            ConditionExpression(
                left=NodeOutputRef(node_id="fetch", path="empty_list"),
                operator=ConditionOperator.IS_EMPTY,
            ),
            ctx,
        )[0]
        is True
    )

    assert (
        evaluate_condition(
            ConditionExpression(
                left=NodeOutputRef(node_id="fetch", path="maybe"),
                operator=ConditionOperator.NOT_EXISTS,
            ),
            ctx,
        )[0]
        is True
    )

    # Bool cannot be compared numerically
    ctx.set_output("fetch", {"count": True, "truncated": False})
    with pytest.raises(ConditionEvaluationError):
        evaluate_condition(
            ConditionExpression(
                left=NodeOutputRef(node_id="fetch", path="count"),
                operator=ConditionOperator.GT,
                right=0,
            ),
            ctx,
        )

    # Partial data safety: truncated=True with count=50
    ctx.set_output("fetch", {"count": 50, "truncated": True})
    assert (
        evaluate_condition(
            ConditionExpression(
                left=NodeOutputRef(node_id="fetch", path="count"),
                operator=ConditionOperator.GT,
                right=5,
            ),
            ctx,
        )[0]
        is True
    )

    with pytest.raises(ConditionEvaluationError):
        evaluate_condition(
            ConditionExpression(
                left=NodeOutputRef(node_id="fetch", path="count"),
                operator=ConditionOperator.EQ,
                right=50,
            ),
            ctx,
        )


def test_graph_runtime_preserves_phase3_ordering_and_rejects_joins() -> None:
    definition = WorkflowDefinition(
        name="Conditional Graph",
        trigger=ManualTrigger(),
        nodes=[
            ActionNode(id="a", tool="utility.current_datetime", params={"timezone": "UTC"}),
            ConditionNode(
                id="cond",
                condition=ConditionExpression(
                    left=NodeOutputRef(node_id="a", path="weekday"),
                    operator=ConditionOperator.EQ,
                    right="Saturday",
                ),
            ),
            ActionNode(
                id="b_true",
                tool="utility.create_text_report",
                params={"title": "T", "body": "Yes"},
            ),
            ActionNode(
                id="c_false",
                tool="utility.create_text_report",
                params={"title": "F", "body": "No"},
            ),
        ],
        edges=[
            WorkflowEdge(source="a", target="cond"),
            WorkflowEdge(source="cond", target="b_true", branch="true"),
            WorkflowEdge(source="cond", target="c_false", branch="false"),
        ],
    )
    runtime = GraphRuntime(definition)
    assert runtime.topological_order[0] == "a"
    assert runtime.topological_order[1] == "cond"

    # Join graph must still be rejected
    join_def = WorkflowDefinition(
        name="Join Graph",
        trigger=ManualTrigger(),
        nodes=[
            ActionNode(id="a", tool="utility.current_datetime", params={"timezone": "UTC"}),
            ActionNode(id="b", tool="utility.current_datetime", params={"timezone": "UTC"}),
            ActionNode(
                id="c",
                tool="utility.create_text_report",
                params={"title": "T", "body": "Join"},
            ),
        ],
        edges=[
            WorkflowEdge(source="a", target="c"),
            WorkflowEdge(source="b", target="c"),
        ],
    )
    with pytest.raises(EngineError):
        GraphRuntime(join_def)
