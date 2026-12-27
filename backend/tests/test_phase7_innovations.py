"""Tests for Phase 7: NL patching, diff/restore, simulation, evidence, and explanations."""

import json
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.compiler.patch_applier import apply_workflow_patch
from app.compiler.patch_schema import WorkflowPatch
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import create_db_engine, create_session_factory, get_db
from app.main import create_app
from app.schemas.workflow_spec import WorkflowDefinition
from app.services.evidence_service import ExecutionReceipt, verify_receipt_checksum


def _base_workflow_def() -> dict[str, Any]:
    return {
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


def _build_client(
    tmp_path: Path,
    *,
    sarvam_handler: Any,
    github_handler: Any | None = None,
    telegram_handler: Any | None = None,
    sarvam_api_key: str | None = "test-sarvam-key",
    with_integration_creds: bool = True,
) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase7_test.db"
    test_settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file}",
        log_level="WARNING",
        sarvam_api_key=sarvam_api_key,
        github_token="test-gh-token" if with_integration_creds else None,
        telegram_bot_token="test-tg-token" if with_integration_creds else None,
        telegram_allowed_chat_id="123456789" if with_integration_creds else None,
    )
    engine = create_db_engine(test_settings.database_url)
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)
    app = create_app(settings_override=test_settings)

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    with TestClient(app) as tc:
        tc.app.state.sarvam_http_client._client = httpx.AsyncClient(  # type: ignore[union-attr]
            base_url="https://api.sarvam.ai",
            transport=httpx.MockTransport(sarvam_handler),
        )
        if github_handler is not None:
            tc.app.state.github_client._client = httpx.AsyncClient(  # type: ignore[union-attr]
                base_url="https://api.github.com",
                transport=httpx.MockTransport(github_handler),
            )
        if telegram_handler is not None:
            tc.app.state.telegram_client._client = httpx.AsyncClient(  # type: ignore[union-attr]
                base_url="https://api.telegram.org",
                transport=httpx.MockTransport(telegram_handler),
            )
        yield tc

    app.dependency_overrides.clear()
    engine.dispose()


def test_patch_applier_rejects_unsafe_and_broken_patches() -> None:
    settings = Settings()
    base_def = WorkflowDefinition.model_validate(_base_workflow_def())

    # 1. Unknown node
    bad_node = WorkflowPatch.model_validate(
        {
            "base_version": 1,
            "operations": [
                {"operation": "update_condition", "node_id": "missing", "right": 10}
            ],
        }
    )
    proposed, issues = apply_workflow_patch(base_def, bad_node, settings=settings)
    assert proposed is None
    assert any(i.code == "unknown_node" for i in issues)

    # 2. Removing upstream node breaks reference
    break_ref = WorkflowPatch.model_validate(
        {
            "base_version": 1,
            "operations": [{"operation": "remove_node", "node_id": "fetch_issues"}],
        }
    )
    proposed2, issues2 = apply_workflow_patch(base_def, break_ref, settings=settings)
    assert proposed2 is None
    assert len(issues2) > 0

    # 3. Unknown tool
    bad_tool = WorkflowPatch.model_validate(
        {
            "base_version": 1,
            "operations": [
                {
                    "operation": "add_node",
                    "node": {
                        "id": "evil",
                        "type": "action",
                        "tool": "shell.exec",
                        "params": {},
                    },
                }
            ],
        }
    )
    proposed3, issues3 = apply_workflow_patch(base_def, bad_tool, settings=settings)
    assert proposed3 is None
    assert any(i.code == "unknown_tool" for i in issues3)


def test_nl_patch_preview_commit_diff_and_restore(tmp_path: Path) -> None:
    def sarvam_handler(request: httpx.Request) -> httpx.Response:
        patch_payload = {
            "status": "patched",
            "summary": "Changed schedule to Friday 10 AM and issue threshold to 10.",
            "patch": {
                "base_version": 1,
                "operations": [
                    {"operation": "update_trigger", "cron": "0 10 * * 5"},
                    {
                        "operation": "update_condition",
                        "node_id": "check_count",
                        "right": 10,
                    },
                ],
            },
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(patch_payload)}}]},
        )

    for tc in _build_client(tmp_path, sarvam_handler=sarvam_handler):
        wf = tc.post("/api/v1/workflows", json={"definition": _base_workflow_def()}).json()
        wf_id = wf["id"]
        v1_id = wf["current_version_id"]

        # Approve & activate v1
        assert (
            tc.post(
                f"/api/v1/workflows/{wf_id}/approve",
                json={"acknowledge_external_side_effects": True},
            ).status_code
            == 201
        )
        assert tc.post(f"/api/v1/workflows/{wf_id}/activate").status_code == 200

        # Preview Hinglish patch
        preview = tc.post(
            f"/api/v1/workflows/{wf_id}/patch/preview",
            json={"instruction": "Monday ki jagah Friday kar do aur issue limit 10 kar do."},
        )
        assert preview.status_code == 200
        pdata = preview.json()
        assert pdata["status"] == "ready"
        assert pdata["diff"]["schedule_affected"] is True
        assert pdata["diff"]["requires_new_approval"] is True
        assert pdata["diff"]["node_diff_status"]["check_count"] == "modified"
        assert pdata["diff"]["node_diff_status"]["fetch_issues"] == "unchanged"
        proposal_id = pdata["proposal_id"]

        # Commit patch -> creates v2, pauses workflow, disables schedule
        commit = tc.post(
            f"/api/v1/workflows/{wf_id}/patch/commit",
            json={"proposal_id": proposal_id},
        )
        assert commit.status_code == 200
        cdata = commit.json()
        assert cdata["current_version_number"] == 2
        assert cdata["status"] == "paused"
        v2_id = cdata["current_version_id"]

        # Duplicate commit of same proposal_id is rejected
        dup_commit = tc.post(
            f"/api/v1/workflows/{wf_id}/patch/commit",
            json={"proposal_id": proposal_id},
        )
        assert dup_commit.status_code == 422

        # Version diff endpoint
        diff_resp = tc.get(
            f"/api/v1/workflows/{wf_id}/diff",
            params={"from_version_id": v1_id, "to_version_id": v2_id},
        )
        assert diff_resp.status_code == 200
        assert len(diff_resp.json()["diff"]["changes"]) == 2

        # Restore v1 -> creates immutable v3 without deleting v1 or v2
        restore_resp = tc.post(f"/api/v1/workflows/{wf_id}/versions/{v1_id}/restore")
        assert restore_resp.status_code == 200
        assert restore_resp.json()["current_version_number"] == 3
        versions = tc.get(f"/api/v1/workflows/{wf_id}/versions").json()
        assert versions["total"] == 3


def test_offline_simulation_and_what_if_without_credentials(tmp_path: Path) -> None:
    tg_called = {"n": 0}

    def tg_handler(request: httpx.Request) -> httpx.Response:
        tg_called["n"] += 1
        return httpx.Response(200, json={"ok": True})

    def sarvam_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "should not be called"})

    # No credentials configured at all
    for tc in _build_client(
        tmp_path,
        sarvam_handler=sarvam_handler,
        telegram_handler=tg_handler,
        sarvam_api_key=None,
        with_integration_creds=False,
    ):
        wf_id = tc.post("/api/v1/workflows", json={"definition": _base_workflow_def()}).json()[
            "id"
        ]

        cmp_resp = tc.post(
            f"/api/v1/workflows/{wf_id}/scenarios/compare",
            json={
                "scenarios": [
                    {
                        "name": "Low (3 issues)",
                        "node_outputs": {
                            "fetch_issues": {
                                "repository": "octocat/hello-world",
                                "count": 3,
                                "issues": [],
                                "truncated": False,
                            }
                        },
                    },
                    {
                        "name": "High (15 issues)",
                        "node_outputs": {
                            "fetch_issues": {
                                "repository": "octocat/hello-world",
                                "count": 15,
                                "issues": [],
                                "truncated": False,
                            }
                        },
                    },
                ]
            },
        )
        assert cmp_resp.status_code == 200
        results = cmp_resp.json()["results"]
        assert results[0]["overall_outcome"] == "would_succeed"
        assert "notify" in results[0]["skipped_nodes"]
        assert results[0]["proposed_external_actions"] == []

        assert results[1]["overall_outcome"] == "would_succeed"
        assert "notify" in results[1]["executed_nodes"]
        assert len(results[1]["proposed_external_actions"]) == 1
        assert results[1]["proposed_external_actions"][0]["executed"] is False

        # Hard side-effect boundary: no Telegram calls, no real WorkflowRun created
        assert tg_called["n"] == 0
        assert tc.get(f"/api/v1/workflows/{wf_id}/runs").json()["total"] == 0


def test_execution_evidence_receipt_and_sarvam_explanation(tmp_path: Path) -> None:
    def gh_handler(request: httpx.Request) -> httpx.Response:
        items = [
            {
                "number": i + 1,
                "title": f"Issue {i + 1}",
                "state": "open",
                "html_url": f"https://github.com/octocat/hello-world/issues/{i + 1}",
            }
            for i in range(8)
        ]
        return httpx.Response(200, json=items, headers={"x-github-request-id": "gh-77"})

    def tg_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"ok": True, "result": {"message_id": 54321, "date": 1766743200}},
        )

    def sarvam_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": (
                                "Aapke repo mein 8 open issues mile, isliye "
                                "Telegram alert bheja gaya."
                            )
                        }
                    }
                ]
            },
            headers={"x-request-id": "sarvam-exp-1"},
        )

    for tc in _build_client(
        tmp_path,
        sarvam_handler=sarvam_handler,
        github_handler=gh_handler,
        telegram_handler=tg_handler,
    ):
        wf_id = tc.post("/api/v1/workflows", json={"definition": _base_workflow_def()}).json()[
            "id"
        ]
        tc.post(
            f"/api/v1/workflows/{wf_id}/approve",
            json={"acknowledge_external_side_effects": True},
        )
        run_id = tc.post(f"/api/v1/workflows/{wf_id}/runs", json={}).json()["run_id"]

        # Wait for completion
        for _ in range(50):
            if tc.get(f"/api/v1/runs/{run_id}").json()["status"] == "succeeded":
                break
            time.sleep(0.05)

        ev = tc.get(f"/api/v1/runs/{run_id}/evidence")
        assert ev.status_code == 200
        ev_data = ev.json()
        assert ev_data["status"] == "succeeded"
        assert ev_data["provider_confirmations"][0]["message_id"] == 54321
        assert ev_data["condition_decisions"]["check_count"] is True

        # JSON receipt + checksum verification
        rec_resp = tc.get(f"/api/v1/runs/{run_id}/receipt?format=json")
        assert rec_resp.status_code == 200
        receipt = ExecutionReceipt.model_validate_json(rec_resp.text)
        assert verify_receipt_checksum(receipt) is True

        # Markdown receipt
        md_resp = tc.get(f"/api/v1/runs/{run_id}/receipt?format=markdown")
        assert md_resp.status_code == 200
        assert "Execution Receipt" in md_resp.text

        # Sarvam explanation
        exp_resp = tc.post(f"/api/v1/runs/{run_id}/explain", json={"language": "hinglish"})
        assert exp_resp.status_code == 200
        assert exp_resp.json()["source"] == "sarvam_llm"
        assert "8 open issues" in exp_resp.json()["explanation"]
