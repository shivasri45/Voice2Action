"""Unit tests for deterministic compiler validators (DAG, tool, schedule, refs)."""

import copy
from datetime import UTC, datetime
from typing import Any

from app.compiler.validator import validate_workflow_definition
from app.core.config import Settings


def _valid_conditional_workflow() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "name": "Weekly GitHub Issue Monitor",
        "description": "Check open issues and alert Telegram if > 5.",
        "trigger": {
            "type": "schedule",
            "cron": "0 10 * * 1",
            "timezone": "Asia/Kolkata",
        },
        "nodes": [
            {
                "id": "fetch_issues",
                "type": "action",
                "tool": "github.list_open_issues",
                "params": {"owner": "octocat", "repository": "hello-world"},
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
                "id": "send_alert",
                "type": "action",
                "tool": "telegram.send_message",
                "params": {
                    "chat_id": "12345",
                    "message": "Too many open issues.",
                },
            },
        ],
        "edges": [
            {"source": "fetch_issues", "target": "check_count"},
            {"source": "check_count", "target": "send_alert", "branch": "true"},
        ],
    }


def test_valid_conditional_scheduled_workflow_passes() -> None:
    settings = Settings(app_env="test")
    fixed_now = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
    wf, res = validate_workflow_definition(
        _valid_conditional_workflow(), settings=settings, now=fixed_now
    )
    assert res.valid is True
    assert wf is not None
    assert res.execution_ready is False  # Planned tools cannot be execution-ready
    assert res.required_integrations == ["github", "telegram"]
    assert res.required_permissions == ["github.issues.read", "telegram.messages.send"]
    assert res.topological_order == ["fetch_issues", "check_count", "send_alert"]
    assert res.schedule_preview is not None
    assert len(res.schedule_preview.next_runs) == 3


def test_rejects_unknown_tool_id() -> None:
    data = _valid_conditional_workflow()
    data["nodes"][0]["tool"] = "banking.transfer_money"
    _, res = validate_workflow_definition(data, settings=Settings(app_env="test"))
    assert res.valid is False
    assert any(e.code == "unknown_tool" for e in res.errors)


def test_rejects_missing_required_tool_param() -> None:
    data = _valid_conditional_workflow()
    del data["nodes"][0]["params"]["repository"]
    _, res = validate_workflow_definition(data, settings=Settings(app_env="test"))
    assert res.valid is False
    assert any(e.code == "missing_required_param" for e in res.errors)


def test_rejects_unexpected_and_invalid_type_params() -> None:
    data = _valid_conditional_workflow()
    data["nodes"][0]["params"]["limit"] = "ten"
    data["nodes"][0]["params"]["extra_arg"] = True
    _, res = validate_workflow_definition(data, settings=Settings(app_env="test"))
    assert res.valid is False
    codes = {e.code for e in res.errors}
    assert "invalid_param_type" in codes
    assert "unexpected_param" in codes


def test_rejects_unsupported_join_node() -> None:
    data = {
        "schema_version": "1.0",
        "name": "Join Workflow",
        "trigger": {"type": "manual"},
        "nodes": [
            {
                "id": "a",
                "type": "action",
                "tool": "utility.current_datetime",
                "params": {},
            },
            {
                "id": "b",
                "type": "action",
                "tool": "utility.current_datetime",
                "params": {},
            },
            {
                "id": "c",
                "type": "action",
                "tool": "telegram.send_message",
                "params": {"chat_id": "1", "message": "joined"},
            },
        ],
        "edges": [
            {"source": "a", "target": "c"},
            {"source": "b", "target": "c"},
        ],
    }
    _, res = validate_workflow_definition(data, settings=Settings(app_env="test"))
    assert res.valid is False
    assert any(e.code == "unsupported_join" for e in res.errors)


def test_rejects_unknown_output_field_and_incompatible_type() -> None:
    data = _valid_conditional_workflow()
    data["nodes"][1]["condition"]["left"] = {
        "node_id": "fetch_issues",
        "path": "issues",
    }
    _, res = validate_workflow_definition(data, settings=Settings(app_env="test"))
    assert res.valid is False
    assert any(e.code == "invalid_condition_operand_type" for e in res.errors)

    data2 = _valid_conditional_workflow()
    data2["nodes"][1]["condition"]["left"] = {
        "node_id": "fetch_issues",
        "path": "nonexistent_field",
    }
    _, res2 = validate_workflow_definition(data2, settings=Settings(app_env="test"))
    assert res2.valid is False
    assert any(e.code == "unknown_output_field" for e in res2.errors)


def test_rejects_incompatible_action_param_reference_type() -> None:
    data = _valid_conditional_workflow()
    data["nodes"][2]["params"]["message"] = {
        "node_id": "fetch_issues",
        "path": "count",
    }
    _, res = validate_workflow_definition(data, settings=Settings(app_env="test"))
    assert res.valid is False
    assert any(e.code == "incompatible_reference_type" for e in res.errors)


def test_rejects_invalid_and_impossible_cron() -> None:
    data = _valid_conditional_workflow()
    data["trigger"] = {"type": "schedule", "cron": "not a cron", "timezone": "UTC"}
    _, res = validate_workflow_definition(data, settings=Settings(app_env="test"))
    assert res.valid is False

    data2 = _valid_conditional_workflow()
    data2["trigger"] = {"type": "schedule", "cron": "0 0 30 2 *", "timezone": "UTC"}
    _, res2 = validate_workflow_definition(data2, settings=Settings(app_env="test"))
    assert res2.valid is False
    assert any(e.code == "impossible_schedule" for e in res2.errors)


def test_rejects_oversized_workflow() -> None:
    settings = Settings(app_env="test", compiler_max_nodes=2)
    _, res = validate_workflow_definition(_valid_conditional_workflow(), settings=settings)
    assert res.valid is False
    assert any(e.code == "max_nodes_exceeded" for e in res.errors)


def test_rejects_credentials_in_params() -> None:
    data = copy.deepcopy(_valid_conditional_workflow())
    data["nodes"][0]["params"]["api_key"] = "ghp_secret"
    _, res = validate_workflow_definition(data, settings=Settings(app_env="test"))
    assert res.valid is False
