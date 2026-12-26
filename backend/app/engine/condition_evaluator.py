"""Deterministic condition evaluator with strict types and partial-data safety."""

from collections.abc import Callable
from typing import Any

from app.engine.context import ExecutionContext
from app.engine.exceptions import ConditionEvaluationError, ReferenceResolutionError
from app.engine.reference_resolver import ResolvedReference, resolve_reference
from app.schemas.workflow_spec import ConditionExpression, ConditionOperator, NodeOutputRef


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _eval_eq(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        if type(left) is not type(right):
            raise ConditionEvaluationError(
                f"Cannot compare boolean with {type(right).__name__} using 'eq'."
            )
        return left == right
    if _is_number(left) and _is_number(right):
        return left == right
    if type(left) is not type(right) and not (left is None or right is None):
        raise ConditionEvaluationError(
            f"Incompatible types for 'eq': {type(left).__name__} and {type(right).__name__}."
        )
    return bool(left == right)


def _eval_neq(left: Any, right: Any) -> bool:
    return not _eval_eq(left, right)


def _eval_numeric(
    op_name: str, cmp_fn: Callable[[int | float, int | float], bool]
) -> Callable[[Any, Any], bool]:
    def _eval(left: Any, right: Any) -> bool:
        if not (_is_number(left) and _is_number(right)):
            raise ConditionEvaluationError(
                f"Operator '{op_name}' requires numeric operands (got "
                f"{type(left).__name__} and {type(right).__name__})."
            )
        return cmp_fn(left, right)

    return _eval


def _eval_contains(left: Any, right: Any) -> bool:
    if isinstance(left, str) and isinstance(right, str):
        return right in left
    if isinstance(left, (list, tuple, set)):
        return right in left
    raise ConditionEvaluationError(
        "Operator 'contains' requires string or collection left operand "
        f"(got {type(left).__name__})."
    )


def _eval_not_contains(left: Any, right: Any) -> bool:
    return not _eval_contains(left, right)


def _eval_in(left: Any, right: Any) -> bool:
    if not isinstance(right, (list, tuple, set, str)):
        raise ConditionEvaluationError(
            "Operator 'in' requires collection or string right operand "
            f"(got {type(right).__name__})."
        )
    if isinstance(right, str) and not isinstance(left, str):
        raise ConditionEvaluationError(
            "Operator 'in' with string requires string left operand."
        )
    return left in right


def _eval_not_in(left: Any, right: Any) -> bool:
    return not _eval_in(left, right)


def _eval_is_empty(left: Any, _right: Any = None) -> bool:
    if left is None:
        return True
    if isinstance(left, (str, list, dict, tuple, set)):
        return len(left) == 0
    raise ConditionEvaluationError(
        f"Operator 'is_empty' requires string, list, dict, or null (got {type(left).__name__})."
    )


def _eval_is_not_empty(left: Any, _right: Any = None) -> bool:
    return not _eval_is_empty(left)


_BINARY_DISPATCH: dict[ConditionOperator, Callable[[Any, Any], bool]] = {
    ConditionOperator.EQ: _eval_eq,
    ConditionOperator.NEQ: _eval_neq,
    ConditionOperator.GT: _eval_numeric("gt", lambda a, b: a > b),
    ConditionOperator.GTE: _eval_numeric("gte", lambda a, b: a >= b),
    ConditionOperator.LT: _eval_numeric("lt", lambda a, b: a < b),
    ConditionOperator.LTE: _eval_numeric("lte", lambda a, b: a <= b),
    ConditionOperator.CONTAINS: _eval_contains,
    ConditionOperator.NOT_CONTAINS: _eval_not_contains,
    ConditionOperator.IN: _eval_in,
    ConditionOperator.NOT_IN: _eval_not_in,
}


def _check_truncated_count_safety(
    *,
    left_ref: NodeOutputRef | None,
    left_resolved: ResolvedReference | None,
    operator: ConditionOperator,
    right_val: Any,
) -> bool | None:
    """Handle partial-data safety when comparing truncated tool counts.

    When a tool returns `truncated=True` and `count=N`, the true total is `>= N`.
    Returns a definite bool when logically certain, raises ConditionEvaluationError
    when uncertain, or returns None if not a truncated count comparison.
    """
    if left_ref is None or left_resolved is None:
        return None
    if left_ref.path != "count" and not left_ref.path.endswith(".count"):
        return None
    if left_resolved.source_output.get("truncated") is not True:
        return None
    if not _is_number(left_resolved.value) or not _is_number(right_val):
        return None

    observed = left_resolved.value
    target = right_val
    # True count >= observed
    if operator == ConditionOperator.GT and observed > target:
        return True
    if operator == ConditionOperator.GTE and observed >= target:
        return True
    if operator == ConditionOperator.LT and observed >= target:
        return False
    if operator == ConditionOperator.LTE and observed > target:
        return False

    if operator in {
        ConditionOperator.EQ,
        ConditionOperator.NEQ,
        ConditionOperator.GT,
        ConditionOperator.GTE,
        ConditionOperator.LT,
        ConditionOperator.LTE,
    }:
        raise ConditionEvaluationError(
            f"Cannot safely evaluate '{operator.value}' on truncated count "
            f"(observed={observed}, truncated=true, target={target})."
        )
    return None


def evaluate_condition(
    expression: ConditionExpression,
    context: ExecutionContext,
) -> tuple[bool, dict[str, Any]]:
    """Deterministically evaluate a ConditionExpression against runtime outputs."""
    op = expression.operator

    if op in {ConditionOperator.EXISTS, ConditionOperator.NOT_EXISTS}:
        if isinstance(expression.left, NodeOutputRef):
            try:
                resolved = resolve_reference(expression.left, context, allow_missing=True)
                exists = resolved.exists and resolved.value is not None
            except ReferenceResolutionError as exc:
                raise ConditionEvaluationError(str(exc)) from exc
        else:
            exists = expression.left is not None
        result = exists if op == ConditionOperator.EXISTS else not exists
        return result, {"operator": op.value, "result": result}

    left_ref = expression.left if isinstance(expression.left, NodeOutputRef) else None
    left_resolved: ResolvedReference | None = None
    try:
        if left_ref is not None:
            left_resolved = resolve_reference(left_ref, context)
            left_val = left_resolved.value
        else:
            left_val = expression.left
    except ReferenceResolutionError as exc:
        raise ConditionEvaluationError(str(exc)) from exc

    if op == ConditionOperator.IS_EMPTY:
        result = _eval_is_empty(left_val)
        return result, {"operator": op.value, "result": result}
    if op == ConditionOperator.IS_NOT_EMPTY:
        result = _eval_is_not_empty(left_val)
        return result, {"operator": op.value, "result": result}

    try:
        if isinstance(expression.right, NodeOutputRef):
            right_val = resolve_reference(expression.right, context).value
        else:
            right_val = expression.right
    except ReferenceResolutionError as exc:
        raise ConditionEvaluationError(str(exc)) from exc

    certain = _check_truncated_count_safety(
        left_ref=left_ref,
        left_resolved=left_resolved,
        operator=op,
        right_val=right_val,
    )
    if certain is not None:
        return certain, {
            "operator": op.value,
            "left": left_val,
            "right": right_val,
            "truncated_certain": True,
            "result": certain,
        }

    fn = _BINARY_DISPATCH.get(op)
    if fn is None:
        raise ConditionEvaluationError(f"Unsupported condition operator '{op.value}'.")

    result = fn(left_val, right_val)
    return result, {
        "operator": op.value,
        "left": left_val,
        "right": right_val,
        "result": result,
    }
