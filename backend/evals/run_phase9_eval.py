"""Phase 9 deterministic patching evaluation and local latency benchmark runner.

Usage:
  cd backend
  $env:PYTHONPATH="."
  .\.venv\Scripts\python.exe evals/run_phase9_eval.py
"""

import statistics
import time
import uuid

from app.compiler.patch_applier import apply_workflow_patch
from app.compiler.patch_schema import WorkflowPatch
from app.compiler.validator import validate_workflow_definition
from app.compiler.workflow_diff import compute_semantic_diff
from app.core.config import Settings
from app.engine.simulator import SimulationRequest, simulate_workflow
from app.integrations.github.client import GitHubClient
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.telegram.client import TelegramClient
from app.schemas.workflow_spec import WorkflowDefinition
from app.tools.builtin import build_tool_registry


def run_eval() -> int:
    settings = Settings(app_env="test")
    registry = build_tool_registry(
        settings=settings,
        sarvam_http_client=SarvamHttpClient(settings),
        github_client=GitHubClient(settings),
        telegram_client=TelegramClient(settings),
    )
    base_def = WorkflowDefinition.model_validate(
        {
            "schema_version": "1.0",
            "version": 1,
            "name": "Monday GitHub Monitor",
            "trigger": {"type": "schedule", "cron": "0 10 * * 1", "timezone": "Asia/Kolkata"},
            "nodes": [
                {
                    "id": "fetch_issues",
                    "type": "action",
                    "tool": "github.list_open_issues",
                    "params": {"owner": "octocat", "repository": "hello-world", "limit": 50},
                },
                {
                    "id": "check_count",
                    "type": "condition",
                    "condition": {
                        "left": {"node_id": "fetch_issues", "path": "count"},
                        "operator": "gt",
                        "right": 5,
                    },
                },
                {
                    "id": "notify",
                    "type": "action",
                    "tool": "telegram.send_message",
                    "params": {"message": "More than 5 open issues!"},
                },
            ],
            "edges": [
                {"source": "fetch_issues", "target": "check_count"},
                {"source": "check_count", "target": "notify", "branch": "true"},
            ],
        }
    )

    patch_cases = [
        ("valid_schedule_change", {"base_version": 1, "operations": [{"operation": "update_trigger", "cron": "0 10 * * 5"}]}, True),
        ("valid_threshold_change", {"base_version": 1, "operations": [{"operation": "update_condition", "node_id": "check_count", "right": 10}]}, True),
        ("valid_param_change", {"base_version": 1, "operations": [{"operation": "update_node_parameters", "node_id": "fetch_issues", "params": {"limit": 25}}]}, True),
        ("valid_rename", {"base_version": 1, "operations": [{"operation": "rename_workflow", "name": "Friday Monitor"}]}, True),
        ("invalid_unknown_node", {"base_version": 1, "operations": [{"operation": "update_condition", "node_id": "ghost", "right": 1}]}, False),
        ("invalid_unauthorized_tool", {"base_version": 1, "operations": [{"operation": "add_node", "node": {"id": "shell", "type": "action", "tool": "shell.exec", "params": {}}}]}, False),
        ("invalid_break_upstream_ref", {"base_version": 1, "operations": [{"operation": "remove_node", "node_id": "fetch_issues"}]}, False),
        ("invalid_stale_base_version", {"base_version": 99, "operations": [{"operation": "rename_workflow", "name": "Stale"}]}, False),
    ]

    passed = 0
    for name, raw_patch, expect_valid in patch_cases:
        patch = WorkflowPatch.model_validate(raw_patch)
        proposed, issues = apply_workflow_patch(base_def, patch, settings=settings)
        ok = (proposed is not None and not issues) == expect_valid
        if ok and proposed is not None:
            diff = compute_semantic_diff(base_def, proposed, registry=registry, settings=settings)
            if name == "valid_rename":
                assert diff.requires_new_approval is False
            else:
                assert diff.requires_new_approval is True
        passed += int(ok)
        print(f"patch_case[{name}]: {'PASS' if ok else 'FAIL'}")

    # Local Latency Benchmarks (N=30 samples)
    val_times_ms: list[float] = []
    sim_times_ms: list[float] = []
    raw_dict = base_def.model_dump(mode="json")
    wf_id = uuid.uuid4()
    ver_id = uuid.uuid4()

    for _ in range(30):
        t0 = time.perf_counter()
        validate_workflow_definition(raw_dict, settings=settings)
        val_times_ms.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        simulate_workflow(
            workflow_id=wf_id,
            workflow_version_id=ver_id,
            definition=base_def,
            registry=registry,
            settings=settings,
            request=SimulationRequest(
                node_outputs={
                    "fetch_issues": {
                        "repository": "octocat/hello-world",
                        "count": 8,
                        "issues": [],
                        "truncated": False,
                    }
                }
            ),
        )
        sim_times_ms.append((time.perf_counter() - t1) * 1000.0)

    print(
        f"Patch eval: {passed}/{len(patch_cases)} passed\n"
        f"Validation latency (N=30): median={statistics.median(val_times_ms):.2f}ms, "
        f"max={max(val_times_ms):.2f}ms\n"
        f"Simulation latency (N=30): median={statistics.median(sim_times_ms):.2f}ms, "
        f"max={max(sim_times_ms):.2f}ms"
    )
    return 0 if passed == len(patch_cases) else 1


if __name__ == "__main__":
    raise SystemExit(run_eval())
