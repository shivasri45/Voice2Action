"""Service layer for workflow approvals, preflight checks, and manual run management."""

import hashlib
import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ConflictError, DomainValidationError, NotFoundError
from app.engine.exceptions import ApprovalRequiredError, PreflightError
from app.engine.preflight import (
    PreflightCheckResult,
    run_preflight_checks,
    summarize_version_requirements,
)
from app.engine.runtime import LocalExecutionManager
from app.engine.state import TERMINAL_RUN_STATUSES
from app.models.workflow import (
    StepRun,
    Workflow,
    WorkflowRun,
    WorkflowRunStatus,
    WorkflowStatus,
    WorkflowVersion,
    WorkflowVersionApproval,
)
from app.schemas.run_api import (
    CancelRunResponse,
    PaginatedWorkflowRunListResponse,
    StepRunListResponse,
    StepRunResponse,
    WorkflowRunAcceptedResponse,
    WorkflowRunCreateRequest,
    WorkflowRunResponse,
    WorkflowVersionApprovalRequest,
    WorkflowVersionApprovalResponse,
)
from app.schemas.workflow_spec import WorkflowDefinition
from app.tools.registry import ToolRegistry


def _request_hash(workflow_id: uuid.UUID, version_id: uuid.UUID) -> str:
    payload = json.dumps(
        {"workflow_id": str(workflow_id), "workflow_version_id": str(version_id)},
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class RunService:
    """Coordinates version approvals, preflight checks, run creation, and cancellation."""

    def __init__(
        self,
        db: Session,
        *,
        registry: ToolRegistry,
        settings: Settings,
        execution_manager: LocalExecutionManager | None = None,
        verified_integrations: dict[str, bool] | None = None,
    ) -> None:
        self.db = db
        self.registry = registry
        self.settings = settings
        self.execution_manager = execution_manager
        self.verified_integrations = verified_integrations

    def _resolve_workflow_and_version(
        self,
        workflow_id: uuid.UUID,
        version_id: uuid.UUID | None = None,
    ) -> tuple[Workflow, WorkflowVersion]:
        workflow = self.db.get(Workflow, workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow '{workflow_id}' not found.")
        target_vid = version_id or workflow.current_version_id
        if target_vid is None:
            raise DomainValidationError("Workflow has no current version.")
        version = self.db.get(WorkflowVersion, target_vid)
        if version is None or version.workflow_id != workflow.id:
            raise NotFoundError(
                f"Workflow version '{target_vid}' not found for workflow '{workflow_id}'."
            )
        return workflow, version

    def _get_latest_approval(self, version_id: uuid.UUID) -> WorkflowVersionApproval | None:
        stmt = (
            select(WorkflowVersionApproval)
            .where(
                WorkflowVersionApproval.workflow_version_id == version_id,
                WorkflowVersionApproval.revoked_at.is_(None),
            )
            .order_by(WorkflowVersionApproval.approved_at.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def approve_version(
        self,
        workflow_id: uuid.UUID,
        payload: WorkflowVersionApprovalRequest,
    ) -> WorkflowVersionApprovalResponse:
        """Create a backend-validated approval bound to an exact immutable version."""
        workflow, version = self._resolve_workflow_and_version(
            workflow_id, payload.workflow_version_id
        )
        if workflow.status == WorkflowStatus.ARCHIVED.value:
            raise ConflictError("Archived workflows cannot be approved.")

        definition = WorkflowDefinition.model_validate(version.definition)
        tools, caps, dests, boundaries = summarize_version_requirements(
            definition, self.registry, self.settings
        )
        if (
            boundaries.get("has_external_write")
            and not payload.acknowledge_external_side_effects
        ):
            raise DomainValidationError(
                "This workflow performs external write side effects (e.g. Telegram). "
                "Set acknowledge_external_side_effects=true to approve."
            )

        approval = WorkflowVersionApproval(
            workflow_id=workflow.id,
            workflow_version_id=version.id,
            approved_tools=tools,
            approved_capabilities=caps,
            approved_destinations=dests,
            side_effect_boundaries=boundaries,
        )
        self.db.add(approval)
        self.db.commit()
        self.db.refresh(approval)
        return WorkflowVersionApprovalResponse.model_validate(approval)

    def get_preflight(
        self,
        workflow_id: uuid.UUID,
        version_id: uuid.UUID | None = None,
    ) -> PreflightCheckResult:
        """Run deterministic preflight checks for a workflow version."""
        workflow, version = self._resolve_workflow_and_version(workflow_id, version_id)
        approval = self._get_latest_approval(version.id)
        return run_preflight_checks(
            workflow=workflow,
            version=version,
            approval=approval,
            registry=self.registry,
            settings=self.settings,
            verified_integrations=self.verified_integrations,
        )

    def create_manual_run(
        self,
        workflow_id: uuid.UUID,
        payload: WorkflowRunCreateRequest,
    ) -> WorkflowRunAcceptedResponse:
        """Validate preflight/approval, persist WorkflowRun, and dispatch execution."""
        workflow, version = self._resolve_workflow_and_version(
            workflow_id, payload.workflow_version_id
        )
        req_hash = _request_hash(workflow.id, version.id)

        if payload.idempotency_key is not None:
            existing = self.db.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.workflow_id == workflow.id,
                    WorkflowRun.idempotency_key == payload.idempotency_key,
                )
            )
            if existing is not None:
                if existing.idempotency_request_hash != req_hash:
                    raise ConflictError(
                        "Idempotency key was already used for a different workflow version."
                    )
                return WorkflowRunAcceptedResponse(
                    run_id=existing.id,
                    workflow_id=existing.workflow_id,
                    workflow_version_id=existing.workflow_version_id,
                    status=WorkflowRunStatus(existing.status),
                )

        approval = self._get_latest_approval(version.id)
        preflight = run_preflight_checks(
            workflow=workflow,
            version=version,
            approval=approval,
            registry=self.registry,
            settings=self.settings,
            verified_integrations=self.verified_integrations,
        )
        if not preflight.approved:
            raise ApprovalRequiredError(
                "Workflow version requires explicit approval before execution.",
                details={"errors": preflight.errors},
            )
        if not preflight.ready:
            raise PreflightError(
                "Workflow preflight validation failed.",
                details={"errors": preflight.errors, "warnings": preflight.warnings},
            )

        run = WorkflowRun(
            workflow_id=workflow.id,
            workflow_version_id=version.id,
            approval_id=preflight.approval_id,
            status=WorkflowRunStatus.PENDING.value,
            trigger_source="manual",
            idempotency_key=payload.idempotency_key,
            idempotency_request_hash=req_hash if payload.idempotency_key else None,
        )
        try:
            self.db.add(run)
            self.db.commit()
            self.db.refresh(run)
        except IntegrityError as exc:
            self.db.rollback()
            if payload.idempotency_key is not None:
                existing = self.db.scalar(
                    select(WorkflowRun).where(
                        WorkflowRun.workflow_id == workflow.id,
                        WorkflowRun.idempotency_key == payload.idempotency_key,
                    )
                )
                if existing is not None:
                    if existing.idempotency_request_hash != req_hash:
                        raise ConflictError(
                            "Idempotency key was already used for a different workflow version."
                        ) from exc
                    return WorkflowRunAcceptedResponse(
                        run_id=existing.id,
                        workflow_id=existing.workflow_id,
                        workflow_version_id=existing.workflow_version_id,
                        status=WorkflowRunStatus(existing.status),
                    )
            raise

        if self.execution_manager is not None:
            self.execution_manager.submit_run(
                run.id,
                verified_integrations=self.verified_integrations,
            )

        return WorkflowRunAcceptedResponse(
            run_id=run.id,
            workflow_id=run.workflow_id,
            workflow_version_id=run.workflow_version_id,
            status=WorkflowRunStatus(run.status),
        )

    def list_runs(
        self,
        workflow_id: uuid.UUID,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> PaginatedWorkflowRunListResponse:
        """List runs for a workflow with bounded pagination."""
        workflow = self.db.get(Workflow, workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow '{workflow_id}' not found.")

        total = (
            self.db.scalar(
                select(func.count())
                .select_from(WorkflowRun)
                .where(WorkflowRun.workflow_id == workflow_id)
            )
            or 0
        )
        rows = list(
            self.db.scalars(
                select(WorkflowRun)
                .where(WorkflowRun.workflow_id == workflow_id)
                .order_by(WorkflowRun.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return PaginatedWorkflowRunListResponse(
            items=[WorkflowRunResponse.model_validate(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def list_all_runs(
        self,
        *,
        workflow_id: uuid.UUID | None = None,
        run_status: WorkflowRunStatus | None = None,
        trigger_source: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> PaginatedWorkflowRunListResponse:
        """List runs across workflows with optional filters and bounded pagination."""
        filters = []
        if workflow_id is not None:
            filters.append(WorkflowRun.workflow_id == workflow_id)
        if run_status is not None:
            filters.append(WorkflowRun.status == run_status.value)
        if trigger_source is not None:
            filters.append(WorkflowRun.trigger_source == trigger_source)

        total = (
            self.db.scalar(select(func.count()).select_from(WorkflowRun).where(*filters)) or 0
        )
        rows = list(
            self.db.scalars(
                select(WorkflowRun)
                .where(*filters)
                .order_by(WorkflowRun.created_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return PaginatedWorkflowRunListResponse(
            items=[WorkflowRunResponse.model_validate(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_run(self, run_id: uuid.UUID) -> WorkflowRunResponse:
        """Retrieve a single workflow run."""
        run = self.db.get(WorkflowRun, run_id)
        if run is None:
            raise NotFoundError(f"Workflow run '{run_id}' not found.")
        return WorkflowRunResponse.model_validate(run)

    def list_step_runs(self, run_id: uuid.UUID) -> StepRunListResponse:
        """Retrieve ordered step execution attempts for a workflow run."""
        run = self.db.get(WorkflowRun, run_id)
        if run is None:
            raise NotFoundError(f"Workflow run '{run_id}' not found.")
        rows = list(
            self.db.scalars(
                select(StepRun)
                .where(StepRun.workflow_run_id == run_id)
                .order_by(StepRun.created_at.asc(), StepRun.attempt_number.asc())
            ).all()
        )
        return StepRunListResponse(
            run_id=run_id,
            items=[StepRunResponse.model_validate(r) for r in rows],
        )

    def cancel_run(self, run_id: uuid.UUID) -> CancelRunResponse:
        """Persist cooperative cancellation request and signal active task if running."""
        run = self.db.get(WorkflowRun, run_id)
        if run is None:
            raise NotFoundError(f"Workflow run '{run_id}' not found.")

        current_status = WorkflowRunStatus(run.status)
        if current_status in TERMINAL_RUN_STATUSES:
            return CancelRunResponse(
                run_id=run.id,
                status=current_status,
                cancellation_requested=run.cancellation_requested_at is not None,
                cancellation_requested_at=run.cancellation_requested_at,
                message=f"Run is already in terminal state '{current_status.value}'.",
            )

        if run.cancellation_requested_at is None:
            run.cancellation_requested_at = datetime.now(UTC)
            self.db.commit()
            self.db.refresh(run)

        if self.execution_manager is not None:
            self.execution_manager.request_cancel(run.id)

        return CancelRunResponse(
            run_id=run.id,
            status=WorkflowRunStatus(run.status),
            cancellation_requested=True,
            cancellation_requested_at=run.cancellation_requested_at,
            message="Cancellation requested. Active or pending steps will halt cooperatively.",
        )
