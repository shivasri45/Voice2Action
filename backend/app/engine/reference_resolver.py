"""Deterministic resolver for upstream NodeOutputRef references."""

from dataclasses import dataclass
from typing import Any

from app.engine.context import ExecutionContext
from app.engine.exceptions import ReferenceResolutionError
from app.models.workflow import StepRunStatus
from app.schemas.workflow_spec import OUTPUT_PATH_PATTERN, NodeOutputRef

MAX_REF_DEPTH = 16


@dataclass(frozen=True)
class ResolvedReference:
    """Resolved value along with metadata about whether it was missing or explicit null."""

    value: Any
    exists: bool
    source_output: dict[str, Any]


def _is_ref_dict(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value.keys()) == {"node_id", "path"}
        and isinstance(value.get("node_id"), str)
        and isinstance(value.get("path"), str)
    )


def resolve_reference(
    ref: NodeOutputRef,
    context: ExecutionContext,
    *,
    allow_missing: bool = False,
) -> ResolvedReference:
    """Resolve a single NodeOutputRef against validated upstream node outputs."""
    if not OUTPUT_PATH_PATTERN.match(ref.path):
        raise ReferenceResolutionError(f"Invalid output reference path '{ref.path}'.")

    parts = ref.path.split(".")
    if len(parts) > MAX_REF_DEPTH:
        raise ReferenceResolutionError(
            f"Output reference path '{ref.path}' exceeds max depth {MAX_REF_DEPTH}."
        )

    status = context.get_node_status(ref.node_id)
    if status != StepRunStatus.SUCCEEDED:
        raise ReferenceResolutionError(
            f"Referenced node '{ref.node_id}' did not succeed (status: '{status.value}')."
        )

    output = context.get_output(ref.node_id)
    if output is None:
        raise ReferenceResolutionError(
            f"Referenced node '{ref.node_id}' produced no output."
        )

    current: Any = output
    for segment in parts:
        if isinstance(current, dict) and segment in current:
            current = current[segment]
        else:
            if allow_missing:
                return ResolvedReference(value=None, exists=False, source_output=output)
            raise ReferenceResolutionError(
                f"Output path '{ref.path}' not found on node '{ref.node_id}'."
            )

    return ResolvedReference(value=current, exists=True, source_output=output)


def resolve_params(value: Any, context: ExecutionContext, *, depth: int = 0) -> Any:
    """Recursively resolve NodeOutputRef values in tool parameters without eval/exec."""
    if depth > MAX_REF_DEPTH:
        raise ReferenceResolutionError(
            f"Parameter nesting exceeds max depth {MAX_REF_DEPTH}."
        )

    if isinstance(value, NodeOutputRef):
        return resolve_reference(value, context).value

    if _is_ref_dict(value):
        ref = NodeOutputRef.model_validate(value)
        return resolve_reference(ref, context).value

    if isinstance(value, dict):
        return {
            k: resolve_params(v, context, depth=depth + 1)
            for k, v in value.items()
        }

    if isinstance(value, list):
        return [resolve_params(item, context, depth=depth + 1) for item in value]

    return value
