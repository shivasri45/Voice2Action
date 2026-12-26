"""Unit tests for WorkflowDefinition schema and DAG structural validation."""

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.workflow_spec import WorkflowDefinition


def sample_workflow_dict() -> dict[str, Any]:
    """Return a valid GitHub Issue Monitor workflow definition."""
    return {
        "schema_version": "1.0",
        "name": "GitHub Issue Monitor",
        "description": "Notify Telegram when open issues exceed threshold.",
        "trigger": {"type": "manual"},
        "nodes": [
            {
                "id": "fetch_issues",
                "type": "action",
                "tool": "github.list_open_issues",
                "params": {"repo": "voice2action/core"},
                "timeout_seconds": 30,
                "retry": {"max_attempts": 2, "backoff_seconds": 1.0},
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
                "params": {"message": "Too many open issues"},
            },
        ],
        "edges": [
            {"source": "fetch_issues", "target": "check_count"},
            {"source": "check_count", "target": "send_alert", "branch": "true"},
        ],
    }


def test_valid_manual_workflow_parses() -> None:
    spec = WorkflowDefinition.model_validate(sample_workflow_dict())
    assert spec.schema_version == "1.0"
    assert spec.version == 1
    assert len(spec.nodes) == 3


def test_valid_scheduled_workflow_parses() -> None:
    data = sample_workflow_dict()
    data["trigger"] = {
        "type": "schedule",
        "cron": "0 9 * * 1-5",
        "timezone": "Asia/Kolkata",
    }
    spec = WorkflowDefinition.model_validate(data)
    assert spec.trigger.type == "schedule"


def test_rejects_invalid_timezone() -> None:
    data = sample_workflow_dict()
    data["trigger"] = {
        "type": "schedule",
        "cron": "0 9 * * *",
        "timezone": "Mars/Olympus",
    }
    with pytest.raises(ValidationError, match="Invalid IANA timezone"):
        WorkflowDefinition.model_validate(data)


def test_rejects_duplicate_node_ids() -> None:
    data = sample_workflow_dict()
    data["nodes"].append(copy.deepcopy(data["nodes"][0]))
    with pytest.raises(ValidationError, match="Duplicate node ID"):
        WorkflowDefinition.model_validate(data)


def test_rejects_invalid_edge_endpoints() -> None:
    data = sample_workflow_dict()
    data["edges"].append({"source": "fetch_issues", "target": "nonexistent_node"})
    with pytest.raises(ValidationError, match="unknown target node"):
        WorkflowDefinition.model_validate(data)


def test_rejects_self_loop() -> None:
    data = sample_workflow_dict()
    data["edges"].append({"source": "fetch_issues", "target": "fetch_issues"})
    with pytest.raises(ValidationError, match="Self-loop"):
        WorkflowDefinition.model_validate(data)


def test_rejects_cyclic_workflow() -> None:
    data = {
        "schema_version": "1.0",
        "name": "Cyclic Workflow",
        "trigger": {"type": "manual"},
        "nodes": [
            {"id": "a", "type": "action", "tool": "http.get", "params": {}},
            {"id": "b", "type": "action", "tool": "http.post", "params": {}},
        ],
        "edges": [
            {"source": "a", "target": "b"},
            {"source": "b", "target": "a"},
        ],
    }
    with pytest.raises(ValidationError, match="cycle"):
        WorkflowDefinition.model_validate(data)


def test_rejects_non_ancestor_output_reference() -> None:
    data = sample_workflow_dict()
    data["nodes"][0]["params"] = {"bad_ref": {"node_id": "send_alert", "path": "message_id"}}
    with pytest.raises(ValidationError, match="not an upstream dependency"):
        WorkflowDefinition.model_validate(data)


def test_rejects_unexpected_extra_fields() -> None:
    data = sample_workflow_dict()
    data["unexpected_field"] = "hack"
    with pytest.raises(ValidationError):
        WorkflowDefinition.model_validate(data)


def test_rejects_embedded_credentials_in_params() -> None:
    data = sample_workflow_dict()
    data["nodes"][0]["params"]["api_key"] = "sk-secret-123"
    with pytest.raises(ValidationError, match="must not embed credentials"):
        WorkflowDefinition.model_validate(data)
