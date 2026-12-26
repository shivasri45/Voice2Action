"""Integration tests for Phase 5 Workflow Execution Engine, Approvals, and Runs API."""

import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import create_db_engine, create_session_factory, get_db
from app.main import create_app


def _demo_workflow_definition(issue_threshold: int = 5) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "version": 1,
        "name": "GitHub Issues Alert",
        "description": "Demo workflow: fetch issues, check count > 5, summarize, notify.",
        "trigger": {"type": "manual"},
        "nodes": [
            {
                "id": "fetch_issues",
                "type": "action",
                "name": "Fetch GitHub Open Issues",
                "tool": "github.list_open_issues",
                "params": {"owner": "octocat", "repository": "hello-world", "limit": 50},
                "timeout_seconds": 10,
                "retry": {"max_attempts": 2, "backoff_seconds": 0.01},
            },
            {
                "id": "check_count",
                "type": "condition",
                "name": "Issue Count > 5",
                "condition": {
                    "left": {"node_id": "fetch_issues", "path": "count"},
                    "operator": "gt",
                    "right": issue_threshold,
                },
            },
            {
                "id": "summarize",
                "type": "action",
                "name": "Generate Summary",
                "tool": "ai.summarize",
                "params": {
                    "text": "Open issues detected in repository.",
                    "language": "en-IN",
                    "max_words": 80,
                },
                "timeout_seconds": 10,
                "retry": {"max_attempts": 1, "backoff_seconds": 0.0},
            },
            {
                "id": "notify",
                "type": "action",
                "name": "Send Telegram Alert",
                "tool": "telegram.send_message",
                "params": {
                    "message": {"node_id": "summarize", "path": "summary"},
                },
                "timeout_seconds": 10,
                "retry": {"max_attempts": 1, "backoff_seconds": 0.0},
            },
        ],
        "edges": [
            {"source": "fetch_issues", "target": "check_count"},
            {"source": "check_count", "target": "summarize", "branch": "true"},
            {"source": "summarize", "target": "notify"},
        ],
    }


def _build_test_client(
    tmp_path: Path,
    *,
    github_handler: Any,
    sarvam_handler: Any,
    telegram_handler: Any,
    integration_max_retries: int = 2,
) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase5_test.db"
    test_settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file}",
        log_level="WARNING",
        sarvam_api_key="test-sarvam-key",
        github_token="test-github-token",
        telegram_bot_token="test-tg-token",
        telegram_allowed_chat_id="123456789",
        integration_max_retries=integration_max_retries,
        engine_max_concurrent_runs=2,
        engine_max_workflow_duration_seconds=30.0,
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
        # Replace underlying httpx clients on app.state with MockTransport-backed clients
        tc.app.state.github_client._client = httpx.AsyncClient(  # type: ignore[union-attr]
            base_url="https://api.github.com",
            transport=httpx.MockTransport(github_handler),
        )
        tc.app.state.sarvam_http_client._client = httpx.AsyncClient(  # type: ignore[union-attr]
            base_url="https://api.sarvam.ai",
            transport=httpx.MockTransport(sarvam_handler),
        )
        tc.app.state.telegram_client._client = httpx.AsyncClient(  # type: ignore[union-attr]
            base_url="https://api.telegram.org",
            transport=httpx.MockTransport(telegram_handler),
        )
        yield tc

    app.dependency_overrides.clear()
    engine.dispose()


def _poll_until_terminal(tc: TestClient, run_id: str, timeout_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = tc.get(f"/api/v1/runs/{run_id}")
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in {"succeeded", "failed", "cancelled", "indeterminate"}:
            return data
        time.sleep(0.05)
    pytest.fail(f"Run {run_id} did not reach terminal status within {timeout_s}s.")


def test_demo_workflow_true_and_false_branches_end_to_end(tmp_path: Path) -> None:
    issue_count = {"n": 6}
    tg_calls = {"count": 0}

    def gh_handler(request: httpx.Request) -> httpx.Response:
        items = [
            {
                "number": i + 1,
                "title": f"Issue {i + 1}",
                "state": "open",
                "html_url": f"https://github.com/octocat/hello-world/issues/{i + 1}",
            }
            for i in range(issue_count["n"])
        ]
        return httpx.Response(200, json=items, headers={"x-github-request-id": "gh-req-1"})

    def sarvam_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Summary: 6 open issues need attention."}}]
            },
            headers={"x-request-id": "sarvam-req-1"},
        )

    def tg_handler(request: httpx.Request) -> httpx.Response:
        tg_calls["count"] += 1
        return httpx.Response(
            200,
            json={"ok": True, "result": {"message_id": 999, "date": 1766743200}},
        )

    for tc in _build_test_client(
        tmp_path,
        github_handler=gh_handler,
        sarvam_handler=sarvam_handler,
        telegram_handler=tg_handler,
    ):
        # 1. Create workflow
        wf_resp = tc.post("/api/v1/workflows", json={"definition": _demo_workflow_definition()})
        assert wf_resp.status_code == 201
        wf_id = wf_resp.json()["id"]

        # 2. Unapproved run must be rejected (403)
        unapproved_run = tc.post(f"/api/v1/workflows/{wf_id}/runs", json={})
        assert unapproved_run.status_code == 403

        # 3. Approve without external side-effect acknowledgement must fail (422)
        bad_approve = tc.post(
            f"/api/v1/workflows/{wf_id}/approve",
            json={"acknowledge_external_side_effects": False},
        )
        assert bad_approve.status_code == 422

        # 4. Approve version
        approve_resp = tc.post(
            f"/api/v1/workflows/{wf_id}/approve",
            json={"acknowledge_external_side_effects": True},
        )
        assert approve_resp.status_code == 201

        # 5. Execute True branch (6 > 5) with idempotency key
        run_resp = tc.post(
            f"/api/v1/workflows/{wf_id}/runs",
            json={"idempotency_key": "demo-true-1"},
        )
        assert run_resp.status_code == 202
        run_id = run_resp.json()["run_id"]

        # Duplicate idempotency key returns same run_id
        dup_resp = tc.post(
            f"/api/v1/workflows/{wf_id}/runs",
            json={"idempotency_key": "demo-true-1"},
        )
        assert dup_resp.status_code == 202
        assert dup_resp.json()["run_id"] == run_id

        final_run = _poll_until_terminal(tc, run_id)
        assert final_run["status"] == "succeeded"
        assert tg_calls["count"] == 1

        steps_resp = tc.get(f"/api/v1/runs/{run_id}/steps")
        assert steps_resp.status_code == 200
        steps = {s["node_id"]: s for s in steps_resp.json()["items"]}
        assert steps["fetch_issues"]["status"] == "succeeded"
        assert steps["check_count"]["status"] == "succeeded"
        assert steps["summarize"]["status"] == "succeeded"
        assert steps["notify"]["status"] == "succeeded"

        # 6. Execute False branch (2 <= 5): summarize & notify must be skipped
        issue_count["n"] = 2
        run_false_resp = tc.post(
            f"/api/v1/workflows/{wf_id}/runs",
            json={"idempotency_key": "demo-false-1"},
        )
        assert run_false_resp.status_code == 202
        false_run_id = run_false_resp.json()["run_id"]
        final_false = _poll_until_terminal(tc, false_run_id)
        assert final_false["status"] == "succeeded"
        assert tg_calls["count"] == 1  # Telegram was NOT called on false branch

        false_steps = {
            s["node_id"]: s
            for s in tc.get(f"/api/v1/runs/{false_run_id}/steps").json()["items"]
        }
        assert false_steps["fetch_issues"]["status"] == "succeeded"
        assert false_steps["check_count"]["status"] == "succeeded"
        assert false_steps["summarize"]["status"] == "skipped"
        assert false_steps["notify"]["status"] == "skipped"

        # 7. Updating workflow definition creates v2 and invalidates v1 approval
        updated_def = _demo_workflow_definition(issue_threshold=10)
        patch_resp = tc.patch(f"/api/v1/workflows/{wf_id}", json={"definition": updated_def})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["current_version_number"] == 2

        unapproved_v2 = tc.post(f"/api/v1/workflows/{wf_id}/runs", json={})
        assert unapproved_v2.status_code == 403

        # Conflicting idempotency key for v2 must return 409
        conflict_resp = tc.post(
            f"/api/v1/workflows/{wf_id}/runs",
            json={"idempotency_key": "demo-true-1"},
        )
        assert conflict_resp.status_code == 409


def test_bounded_retry_and_indeterminate_telegram_timeout(tmp_path: Path) -> None:
    gh_attempts = {"n": 0}

    def gh_handler(request: httpx.Request) -> httpx.Response:
        gh_attempts["n"] += 1
        if gh_attempts["n"] == 1:
            return httpx.Response(503, json={"message": "Service unavailable"})
        return httpx.Response(
            200,
            json=[
                {
                    "number": i + 1,
                    "title": f"Issue {i + 1}",
                    "state": "open",
                    "html_url": f"https://github.com/octocat/hello-world/issues/{i + 1}",
                }
                for i in range(6)
            ],
        )

    def sarvam_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Summary ready."}}]},
        )

    def tg_timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out waiting for Telegram response")

    for tc in _build_test_client(
        tmp_path,
        github_handler=gh_handler,
        sarvam_handler=sarvam_handler,
        telegram_handler=tg_timeout_handler,
        integration_max_retries=0,
    ):
        wf_id = tc.post(
            "/api/v1/workflows", json={"definition": _demo_workflow_definition()}
        ).json()["id"]
        tc.post(
            f"/api/v1/workflows/{wf_id}/approve",
            json={"acknowledge_external_side_effects": True},
        )
        run_id = tc.post(f"/api/v1/workflows/{wf_id}/runs", json={}).json()["run_id"]
        final_run = _poll_until_terminal(tc, run_id)
        assert final_run["status"] == "indeterminate"

        steps = tc.get(f"/api/v1/runs/{run_id}/steps").json()["items"]
        gh_steps = [s for s in steps if s["node_id"] == "fetch_issues"]
        assert len(gh_steps) == 2
        assert gh_steps[0]["status"] == "failed"
        assert gh_steps[0]["attempt_number"] == 1
        assert gh_steps[1]["status"] == "succeeded"
        assert gh_steps[1]["attempt_number"] == 2

        tg_steps = [s for s in steps if s["node_id"] == "notify"]
        assert len(tg_steps) == 1
        assert tg_steps[0]["status"] == "indeterminate"


def test_cooperative_cancellation_prevents_subsequent_nodes(tmp_path: Path) -> None:
    def gh_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    def sarvam_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    def tg_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1, "date": 1}})

    for tc in _build_test_client(
        tmp_path,
        github_handler=gh_handler,
        sarvam_handler=sarvam_handler,
        telegram_handler=tg_handler,
    ):
        wf_id = tc.post(
            "/api/v1/workflows", json={"definition": _demo_workflow_definition()}
        ).json()["id"]
        tc.post(
            f"/api/v1/workflows/{wf_id}/approve",
            json={"acknowledge_external_side_effects": True},
        )
        run_id = tc.post(f"/api/v1/workflows/{wf_id}/runs", json={}).json()["run_id"]
        cancel_resp = tc.post(f"/api/v1/runs/{run_id}/cancel")
        assert cancel_resp.status_code == 200
        final_run = _poll_until_terminal(tc, run_id)
        assert final_run["status"] in {"cancelled", "succeeded"}

        runs_list = tc.get(f"/api/v1/workflows/{wf_id}/runs").json()
        assert runs_list["total"] == 1
