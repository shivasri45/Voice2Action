"""Tests for Phase 6 scheduling, lifecycle, dispatch, and startup reconciliation."""

import asyncio
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import DomainValidationError
from app.db.base import Base
from app.db.session import create_db_engine, create_session_factory, get_db
from app.main import create_app
from app.models.schedule import OccurrenceStatus, ScheduleStatus, WorkflowSchedule
from app.models.workflow import (
    StepRun,
    StepRunStatus,
    Workflow,
    WorkflowRun,
    WorkflowRunStatus,
    WorkflowStatus,
    WorkflowVersion,
    WorkflowVersionApproval,
)
from app.scheduler.reconciliation import run_startup_reconciliation
from app.scheduler.triggers import compute_next_occurrences, validate_cron_and_timezone


def _scheduled_workflow_def(
    cron: str = "0 9 * * *", tz: str = "Asia/Kolkata"
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "version": 1,
        "name": "Scheduled Time Report",
        "trigger": {"type": "schedule", "cron": cron, "timezone": tz},
        "nodes": [
            {
                "id": "get_time",
                "type": "action",
                "tool": "utility.current_datetime",
                "params": {"timezone": tz},
            }
        ],
        "edges": [],
    }


def _build_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "phase6_test.db"
    test_settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file}",
        log_level="WARNING",
        scheduler_enabled=True,
        scheduler_min_interval_seconds=300,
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
        yield tc

    app.dependency_overrides.clear()
    engine.dispose()


def test_schedule_validation_daily_weekly_monthly_dst_and_min_interval() -> None:
    # Daily, weekly, monthly valid
    for cron in ["0 9 * * *", "0 10 * * 1", "0 8 1 * *"]:
        parsed_cron, tz = validate_cron_and_timezone(
            cron, "Asia/Kolkata", min_interval_seconds=300
        )
        assert parsed_cron == cron
        assert str(tz) == "Asia/Kolkata"

    # Too frequent (* * * * * = 60s < 300s)
    with pytest.raises(DomainValidationError):
        validate_cron_and_timezone("* * * * *", "UTC", min_interval_seconds=300)

    # Invalid timezone
    with pytest.raises(DomainValidationError):
        validate_cron_and_timezone("0 9 * * *", "Mars/Olympus", min_interval_seconds=300)

    # DST transition check (America/New_York spring forward 2026-03-08)
    _, occs = compute_next_occurrences(
        "0 9 * * *",
        "America/New_York",
        count=3,
        min_interval_seconds=300,
        now=datetime(2026, 3, 7, 12, 0, tzinfo=UTC),
    )
    assert len(occs) == 3
    # 09:00 EST (-05:00) on Mar 7 -> 14:00Z, 09:00 EDT (-04:00) on Mar 8 -> 13:00Z
    assert occs[0][0].hour == 14
    assert occs[1][0].hour == 13


def test_workflow_scheduling_lifecycle_and_version_safety(tmp_path: Path) -> None:
    for tc in _build_client(tmp_path):
        wf_id = tc.post(
            "/api/v1/workflows", json={"definition": _scheduled_workflow_def()}
        ).json()["id"]

        # Cannot activate without approval
        assert tc.post(f"/api/v1/workflows/{wf_id}/activate").status_code == 403

        # Approve v1 and activate
        assert (
            tc.post(
                f"/api/v1/workflows/{wf_id}/approve",
                json={"acknowledge_external_side_effects": False},
            ).status_code
            == 201
        )
        act_resp = tc.post(f"/api/v1/workflows/{wf_id}/activate")
        assert act_resp.status_code == 200
        sched = act_resp.json()
        assert sched["status"] == "active"
        assert tc.get("/api/v1/scheduler/status").json()["active_schedules"] == 1

        # Pause and resume
        pause_resp = tc.post(f"/api/v1/workflows/{wf_id}/pause")
        assert pause_resp.status_code == 200
        assert pause_resp.json()["status"] == "paused"

        resume_resp = tc.post(f"/api/v1/workflows/{wf_id}/resume")
        assert resume_resp.status_code == 200
        assert resume_resp.json()["status"] == "active"

        # Modifying executable definition creates v2, pauses workflow, disables schedule
        patch_resp = tc.patch(
            f"/api/v1/workflows/{wf_id}",
            json={"definition": _scheduled_workflow_def(cron="0 18 * * *")},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["current_version_number"] == 2
        assert patch_resp.json()["status"] == "paused"
        assert tc.get(f"/api/v1/workflows/{wf_id}/schedule").json()["status"] == "disabled"

        # Resume must fail until v2 is explicitly approved
        assert tc.post(f"/api/v1/workflows/{wf_id}/resume").status_code == 403

        # Schedule preview endpoint
        prev = tc.post(
            "/api/v1/schedules/preview",
            json={"cron": "0 18 * * *", "timezone": "Asia/Kolkata", "count": 3},
        )
        assert prev.status_code == 200
        assert len(prev.json()["occurrences"]) == 3


def test_scheduled_dispatch_duplicate_and_overlap_protection(tmp_path: Path) -> None:
    for tc in _build_client(tmp_path):
        wf_id = tc.post(
            "/api/v1/workflows", json={"definition": _scheduled_workflow_def()}
        ).json()["id"]
        tc.post(
            f"/api/v1/workflows/{wf_id}/approve",
            json={"acknowledge_external_side_effects": False},
        )
        sched_id = uuid.UUID(
            tc.post(f"/api/v1/workflows/{wf_id}/activate").json()["id"]
        )
        dispatcher = tc.app.state.scheduler_manager.dispatcher  # type: ignore[union-attr]
        occ_time = datetime(2026, 12, 27, 3, 30, tzinfo=UTC)

        # Dispatch once
        occ1 = asyncio.run(dispatcher.dispatch_occurrence(sched_id, occ_time))
        assert occ1 is not None
        assert occ1.status == OccurrenceStatus.DISPATCHED.value
        assert occ1.run_id is not None

        # Duplicate occurrence with exact same timestamp returns same occurrence & run
        occ2 = asyncio.run(dispatcher.dispatch_occurrence(sched_id, occ_time))
        assert occ2 is not None
        assert occ2.id == occ1.id
        assert occ2.run_id == occ1.run_id

        # Overlap protection: simulate an active running WorkflowRun
        session_factory = tc.app.state.session_factory  # type: ignore[union-attr]
        with session_factory() as db:
            wf_uuid = uuid.UUID(wf_id)
            wf = db.get(Workflow, wf_uuid)
            assert wf is not None and wf.current_version_id is not None
            active_run = WorkflowRun(
                workflow_id=wf_uuid,
                workflow_version_id=wf.current_version_id,
                status=WorkflowRunStatus.RUNNING.value,
                trigger_source="manual",
            )
            db.add(active_run)
            db.commit()

        occ_overlap = asyncio.run(
            dispatcher.dispatch_occurrence(sched_id, occ_time + timedelta(days=1))
        )
        assert occ_overlap is not None
        assert occ_overlap.status == OccurrenceStatus.SKIPPED.value
        assert "skip_if_running" in (occ_overlap.reason or "")


def test_startup_reconciliation_handles_interrupted_and_missed_runs(tmp_path: Path) -> None:
    db_file = tmp_path / "reconcile.db"
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file}",
        scheduler_misfire_grace_seconds=60,
    )
    engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)

    with session_factory() as db:
        wf = Workflow(name="Recovery Test", status=WorkflowStatus.ACTIVE.value)
        db.add(wf)
        db.flush()
        ver = WorkflowVersion(
            workflow_id=wf.id,
            version_number=1,
            definition=_scheduled_workflow_def(),
        )
        db.add(ver)
        db.flush()
        wf.current_version_id = ver.id

        # 1. Interrupted normal run
        run_normal = WorkflowRun(
            workflow_id=wf.id,
            workflow_version_id=ver.id,
            status=WorkflowRunStatus.RUNNING.value,
            trigger_source="scheduled",
        )
        db.add(run_normal)
        db.flush()
        db.add(
            StepRun(
                workflow_run_id=run_normal.id,
                node_id="get_time",
                tool_id="utility.current_datetime",
                status=StepRunStatus.RUNNING.value,
                attempt_number=1,
            )
        )

        # 2. Interrupted external_write (telegram.send_message) -> must become indeterminate
        run_ext = WorkflowRun(
            workflow_id=wf.id,
            workflow_version_id=ver.id,
            status=WorkflowRunStatus.RUNNING.value,
            trigger_source="manual",
        )
        db.add(run_ext)
        db.flush()
        db.add(
            StepRun(
                workflow_run_id=run_ext.id,
                node_id="notify",
                tool_id="telegram.send_message",
                status=StepRunStatus.RUNNING.value,
                attempt_number=1,
            )
        )

        # 3. Active schedule with missed next_run_at in the past
        past_due = datetime.now(UTC) - timedelta(hours=2)
        sched = WorkflowSchedule(
            workflow_id=wf.id,
            workflow_version_id=ver.id,
            cron_expression="0 9 * * *",
            timezone="UTC",
            status=ScheduleStatus.ACTIVE.value,
            next_run_at=past_due,
        )
        db.add(sched)
        db.add(
            WorkflowVersionApproval(
                workflow_id=wf.id,
                workflow_version_id=ver.id,
                approved_tools=["utility.current_datetime"],
                approved_capabilities=["utility.datetime.read"],
                approved_destinations={},
                side_effect_boundaries={},
            )
        )
        db.commit()
        run_normal_id = run_normal.id
        run_ext_id = run_ext.id
        sched_id = sched.id

    from app.integrations.github.client import GitHubClient
    from app.integrations.sarvam.client import SarvamHttpClient
    from app.integrations.telegram.client import TelegramClient
    from app.tools.builtin import build_tool_registry

    registry = build_tool_registry(
        settings=settings,
        sarvam_http_client=SarvamHttpClient(settings),
        github_client=GitHubClient(settings),
        telegram_client=TelegramClient(settings),
    )

    report = run_startup_reconciliation(
        session_factory=session_factory,
        registry=registry,
        settings=settings,
    )
    assert report.interrupted_runs == 2
    assert report.missed_occurrences == 1
    assert report.restored_schedules == 1

    with session_factory() as db:
        r1 = db.get(WorkflowRun, run_normal_id)
        r2 = db.get(WorkflowRun, run_ext_id)
        s = db.get(WorkflowSchedule, sched_id)
        assert r1 is not None and r1.status == WorkflowRunStatus.INTERRUPTED.value
        assert r2 is not None and r2.status == WorkflowRunStatus.INDETERMINATE.value
        assert s is not None and s.next_run_at is not None
        assert s.next_run_at.replace(tzinfo=UTC) > datetime.now(UTC)

    engine.dispose()
