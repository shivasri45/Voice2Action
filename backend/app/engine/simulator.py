"""Side-effect-free offline workflow simulator and what-if scenario analyzer."""

import uuid
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.core.exceptions import DomainValidationError
from app.engine.condition_evaluator import evaluate_condition
from app.engine.context import ExecutionContext
from app.engine.exceptions import ConditionEvaluationError, ReferenceResolutionError
from app.engine.graph_runtime import GraphRuntime
from app.engine.reference_resolver import resolve_params
from app.models.workflow import StepRunStatus
from app.schemas.workflow_spec import ActionNode, ConditionNode, WorkflowDefinition
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolSideEffect


class SimulationNodeTrace(BaseModel):
    """Single node outcome inside a simulation run."""

    model_config = ConfigDict(extra="forbid")

    node_id: str
    node_type: Literal["action", "condition"]
    tool_id: str | None = None
    simulation_status: Literal["would_execute", "would_skip", "blocked", "unknown"]
    condition_result: bool | None = None
    resolved_params: dict[str, Any] | None = None
    simulated_output: dict[str, Any] | None = None
    proposed_external_action: dict[str, Any] | None = None
    error: str | None = None


class SimulationRequest(BaseModel):
    """Request payload for POST /api/v1/workflows/{workflow_id}/simulate."""

    model_config = ConfigDict(extra="forbid")

    workflow_version_id: uuid.UUID | None = None
    scenario_name: str = Field(default="Default Simulation", min_length=1, max_length=120)
    node_outputs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    simulated_now: datetime | None = None


class SimulationReport(BaseModel):
    """Side-effect-free simulation report (never invokes external write handlers)."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["offline_simulation"] = "offline_simulation"
    banner: str = "SIMULATION — No external actions are performed."
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    scenario_name: str
    overall_outcome: Literal["would_succeed", "would_fail", "blocked"]
    executed_nodes: list[str] = Field(default_factory=list)
    skipped_nodes: list[str] = Field(default_factory=list)
    proposed_external_actions: list[dict[str, Any]] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    trace: list[SimulationNodeTrace] = Field(default_factory=list)


class ScenarioDefinition(BaseModel):
    """Single named what-if scenario for multi-scenario comparison."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=120)
    node_outputs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    simulated_now: datetime | None = None


class ScenarioCompareRequest(BaseModel):
    """Request payload for POST /api/v1/workflows/{workflow_id}/scenarios/compare."""

    model_config = ConfigDict(extra="forbid")

    workflow_version_id: uuid.UUID | None = None
    scenarios: list[ScenarioDefinition] = Field(..., min_length=1, max_length=10)


class ScenarioCompareResponse(BaseModel):
    """Comparison across bounded what-if simulation scenarios."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["offline_simulation"] = "offline_simulation"
    banner: str = "SIMULATION — No external actions are performed."
    workflow_id: uuid.UUID
    workflow_version_id: uuid.UUID
    results: list[SimulationReport]


def _simulate_tool_output(
    *,
    tool_id: str,
    validated_params: dict[str, Any],
    override: dict[str, Any] | None,
    controlled_now: datetime,
) -> dict[str, Any]:
    """Produce deterministic schema-compliant fixture output without network calls."""
    if override is not None:
        return override

    if tool_id == "github.list_repositories":
        owner = validated_params.get("owner") or "example-owner"
        return {
            "repositories": [
                {
                    "owner": owner,
                    "name": "example-repo",
                    "full_name": f"{owner}/example-repo",
                    "private": False,
                    "html_url": f"https://github.com/{owner}/example-repo",
                }
            ],
            "count": 1,
            "truncated": False,
        }

    if tool_id == "github.list_open_issues":
        owner = validated_params.get("owner", "example-owner")
        repo = validated_params.get("repository", "example-repo")
        return {
            "repository": f"{owner}/{repo}",
            "count": 0,
            "issues": [],
            "truncated": False,
        }

    if tool_id == "telegram.send_message":
        return {
            "status": "sent",
            "message_id": 0,
            "sent_at": controlled_now.isoformat(),
            "sent": True,
        }

    if tool_id == "ai.summarize":
        lang = validated_params.get("language", "en-IN")
        text_preview = str(validated_params.get("text", ""))[:80]
        return {
            "summary": f"[SIMULATED SUMMARY ({lang})]: {text_preview}",
            "language": lang,
        }

    if tool_id == "utility.current_datetime":
        tz_name = validated_params.get("timezone", "UTC")
        try:
            tz = ZoneInfo(tz_name)
        except ZoneInfoNotFoundError as exc:
            raise DomainValidationError(f"Invalid IANA timezone '{tz_name}'.") from exc
        current = controlled_now.astimezone(tz)
        iso_str = current.isoformat()
        return {
            "datetime": iso_str,
            "timezone": tz_name,
            "weekday": current.strftime("%A"),
            "iso": iso_str,
            "date": current.date().isoformat(),
            "time": current.time().strftime("%H:%M:%S"),
        }

    if tool_id == "utility.create_text_report":
        title = validated_params["title"]
        sections = validated_params.get("sections", [])
        body = validated_params.get("body")
        lines = [f"# {title}"]
        if body:
            lines.extend(["", body])
        for sec in sections:
            lines.extend(["", f"## {sec['heading']}", "", sec["content"]])
        report_text = "\n".join(lines)
        return {
            "title": title,
            "format": "markdown",
            "content": report_text,
            "report_text": report_text,
            "length": len(report_text),
        }

    return {}


def simulate_workflow(
    *,
    workflow_id: uuid.UUID,
    workflow_version_id: uuid.UUID,
    definition: WorkflowDefinition,
    registry: ToolRegistry,
    settings: Settings,
    request: SimulationRequest,
) -> SimulationReport:
    """Run deterministic offline DAG simulation without invoking external handlers."""
    controlled_now = (request.simulated_now or datetime.now(UTC)).astimezone(UTC)
    graph_runtime = GraphRuntime(definition, max_depth=settings.compiler_max_depth)

    context = ExecutionContext(
        run_id=uuid.uuid4(),
        workflow_id=workflow_id,
        workflow_version_id=workflow_version_id,
        definition=definition,
        approved_capabilities=set(),
        approved_destinations={},
        max_duration_seconds=60.0,
        max_retained_output_bytes=settings.engine_max_retained_output_bytes,
    )

    trace: list[SimulationNodeTrace] = []
    executed_nodes: list[str] = []
    skipped_nodes: list[str] = []
    proposed_external: list[dict[str, Any]] = []
    req_perms: list[str] = []
    warnings: list[str] = [
        "Offline simulation uses deterministic fixtures or supplied overrides; "
        "live provider responses and network conditions may differ."
    ]
    overall_outcome: Literal["would_succeed", "would_fail", "blocked"] = "would_succeed"

    for node_id in graph_runtime.topological_order:
        node = graph_runtime.node_map[node_id]

        if (
            overall_outcome != "would_succeed"
            or graph_runtime.is_branch_inactive(node_id, context)
            or not graph_runtime.is_node_eligible(node_id, context)
        ):
            context.set_node_status(node_id, StepRunStatus.SKIPPED)
            skipped_nodes.append(node_id)
            trace.append(
                SimulationNodeTrace(
                    node_id=node_id,
                    node_type=node.type,
                    tool_id=node.tool if isinstance(node, ActionNode) else None,
                    simulation_status="would_skip",
                )
            )
            continue

        if isinstance(node, ConditionNode):
            try:
                decision, details = evaluate_condition(node.condition, context)
                context.set_branch_decision(node_id, decision)
                context.set_output(node_id, details)
                context.set_node_status(node_id, StepRunStatus.SUCCEEDED)
                executed_nodes.append(node_id)
                trace.append(
                    SimulationNodeTrace(
                        node_id=node_id,
                        node_type="condition",
                        simulation_status="would_execute",
                        condition_result=decision,
                        simulated_output=details,
                    )
                )
            except ConditionEvaluationError as exc:
                context.set_node_status(node_id, StepRunStatus.FAILED)
                overall_outcome = "would_fail"
                trace.append(
                    SimulationNodeTrace(
                        node_id=node_id,
                        node_type="condition",
                        simulation_status="blocked",
                        error=exc.message,
                    )
                )
            continue

        assert isinstance(node, ActionNode)
        defn = registry.get_definition(node.tool)
        if defn is None:
            context.set_node_status(node_id, StepRunStatus.FAILED)
            overall_outcome = "blocked"
            trace.append(
                SimulationNodeTrace(
                    node_id=node_id,
                    node_type="action",
                    tool_id=node.tool,
                    simulation_status="blocked",
                    error=f"Tool '{node.tool}' is not registered.",
                )
            )
            continue

        for perm in defn.required_permissions:
            if perm not in req_perms:
                req_perms.append(perm)

        try:
            resolved_params = resolve_params(node.params, context)
            validated_in = defn.input_model.model_validate(resolved_params).model_dump(
                mode="json", exclude_none=True
            )
        except (ReferenceResolutionError, ValidationError) as exc:
            context.set_node_status(node_id, StepRunStatus.FAILED)
            overall_outcome = "would_fail"
            trace.append(
                SimulationNodeTrace(
                    node_id=node_id,
                    node_type="action",
                    tool_id=node.tool,
                    simulation_status="blocked",
                    error=str(exc),
                )
            )
            continue

        override = request.node_outputs.get(node_id)
        try:
            raw_out = _simulate_tool_output(
                tool_id=node.tool,
                validated_params=validated_in,
                override=override,
                controlled_now=controlled_now,
            )
            validated_out = defn.output_model.model_validate(raw_out).model_dump(mode="json")
        except (ValidationError, DomainValidationError) as exc:
            context.set_node_status(node_id, StepRunStatus.FAILED)
            overall_outcome = "would_fail"
            trace.append(
                SimulationNodeTrace(
                    node_id=node_id,
                    node_type="action",
                    tool_id=node.tool,
                    simulation_status="blocked",
                    resolved_params=validated_in,
                    error=f"Simulated output failed contract validation: {exc}",
                )
            )
            continue

        proposed_action: dict[str, Any] | None = None
        if defn.side_effect == ToolSideEffect.EXTERNAL_WRITE:
            proposed_action = {
                "node_id": node_id,
                "tool": node.tool,
                "destination": validated_in.get("chat_id")
                or settings.telegram_allowed_chat_id
                or "(configured approved chat)",
                "message": validated_in.get("message"),
                "executed": False,
            }
            proposed_external.append(proposed_action)

        context.set_output(node_id, validated_out)
        context.set_node_status(node_id, StepRunStatus.SUCCEEDED)
        executed_nodes.append(node_id)
        trace.append(
            SimulationNodeTrace(
                node_id=node_id,
                node_type="action",
                tool_id=node.tool,
                simulation_status="would_execute",
                resolved_params=validated_in,
                simulated_output=validated_out,
                proposed_external_action=proposed_action,
            )
        )

    return SimulationReport(
        workflow_id=workflow_id,
        workflow_version_id=workflow_version_id,
        scenario_name=request.scenario_name,
        overall_outcome=overall_outcome,
        executed_nodes=executed_nodes,
        skipped_nodes=skipped_nodes,
        proposed_external_actions=proposed_external,
        required_permissions=req_perms,
        warnings=warnings,
        trace=trace,
    )
