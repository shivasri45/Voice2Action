"""Workflow management service handling transactions and versioning."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.schedule import ScheduleStatus, WorkflowSchedule
from app.models.workflow import Workflow, WorkflowStatus, WorkflowVersion
from app.repositories.workflow_repository import WorkflowRepository
from app.scheduler.manager import SchedulerManager
from app.schemas.workflow_api import (
    PaginatedWorkflowListResponse,
    PaginatedWorkflowVersionListResponse,
    WorkflowCreateRequest,
    WorkflowDetailResponse,
    WorkflowResponse,
    WorkflowUpdateRequest,
    WorkflowVersionResponse,
)
from app.schemas.workflow_spec import WorkflowDefinition


def _comparable_executable_definition(definition: dict[str, Any]) -> dict[str, Any]:
    """Strip server-managed version number and metadata-only fields for diffing."""
    comparable = dict(definition)
    comparable.pop("version", None)
    comparable.pop("name", None)
    comparable.pop("description", None)
    return comparable


def _to_workflow_response(workflow: Workflow) -> WorkflowResponse:
    current_version_number = (
        workflow.current_version.version_number
        if workflow.current_version is not None
        else None
    )
    return WorkflowResponse(
        id=workflow.id,
        name=workflow.name,
        description=workflow.description,
        status=WorkflowStatus(workflow.status),
        current_version_id=workflow.current_version_id,
        current_version_number=current_version_number,
        created_at=workflow.created_at,
        updated_at=workflow.updated_at,
    )


def _to_workflow_detail_response(workflow: Workflow) -> WorkflowDetailResponse:
    base = _to_workflow_response(workflow)
    current_definition = (
        workflow.current_version.definition if workflow.current_version is not None else None
    )
    return WorkflowDetailResponse(
        **base.model_dump(),
        current_definition=current_definition,
    )


class WorkflowService:
    """Orchestrates workflow creation, retrieval, updates, versioning, and archiving."""

    def __init__(
        self,
        db: Session,
        *,
        scheduler_manager: SchedulerManager | None = None,
    ) -> None:
        self.db = db
        self.repo = WorkflowRepository(db)
        self.scheduler_manager = scheduler_manager

    def create_workflow(self, payload: WorkflowCreateRequest) -> WorkflowDetailResponse:
        """Create a new draft workflow and its initial immutable version."""
        definition_dict = payload.definition.model_dump(mode="json")
        try:
            workflow = self.repo.create_workflow_with_version(
                name=payload.definition.name,
                description=payload.definition.description,
                definition=definition_dict,
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        created = self.repo.get_by_id(workflow.id)
        if created is None:
            raise NotFoundError("Created workflow could not be reloaded.")
        return _to_workflow_detail_response(created)

    def list_workflows(
        self,
        *,
        limit: int,
        offset: int,
        status: WorkflowStatus | None = None,
        include_archived: bool = False,
    ) -> PaginatedWorkflowListResponse:
        """List workflows with bounded pagination."""
        items, total = self.repo.list_workflows(
            limit=limit,
            offset=offset,
            status=status,
            include_archived=include_archived,
        )
        return PaginatedWorkflowListResponse(
            items=[_to_workflow_response(w) for w in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_workflow(self, workflow_id: uuid.UUID) -> WorkflowDetailResponse:
        """Retrieve a single workflow and its current definition."""
        workflow = self.repo.get_by_id(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow '{workflow_id}' was not found.")
        return _to_workflow_detail_response(workflow)

    def update_workflow(
        self, workflow_id: uuid.UUID, payload: WorkflowUpdateRequest
    ) -> WorkflowDetailResponse:
        """Update workflow metadata and create a new immutable version if definition changed."""
        workflow = self.repo.get_by_id(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow '{workflow_id}' was not found.")
        if workflow.status == WorkflowStatus.ARCHIVED.value:
            raise ConflictError("Archived workflows cannot be modified.")

        try:
            if payload.definition is not None:
                incoming_def = payload.definition.model_dump(mode="json")
                current_def = (
                    workflow.current_version.definition
                    if workflow.current_version is not None
                    else {}
                )

                workflow.name = (
                    payload.name if payload.name is not None else payload.definition.name
                )
                workflow.description = (
                    payload.description
                    if "description" in payload.model_fields_set
                    else payload.definition.description
                )

                if _comparable_executable_definition(
                    incoming_def
                ) != _comparable_executable_definition(current_def):
                    next_version = self.repo.get_max_version_number(workflow.id) + 1
                    self.repo.add_version(
                        workflow=workflow,
                        version_number=next_version,
                        definition=incoming_def,
                    )
                    # Version safety: pause active schedule until new version is approved
                    if workflow.status == WorkflowStatus.ACTIVE.value:
                        workflow.status = WorkflowStatus.PAUSED.value
                    sched = self.db.scalar(
                        select(WorkflowSchedule).where(
                            WorkflowSchedule.workflow_id == workflow.id
                        )
                    )
                    if sched is not None and sched.status != ScheduleStatus.DISABLED.value:
                        sched.status = ScheduleStatus.DISABLED.value
                        if self.scheduler_manager is not None:
                            self.scheduler_manager.unregister_schedule(sched.id)
            else:
                if payload.name is not None:
                    workflow.name = payload.name
                if "description" in payload.model_fields_set:
                    workflow.description = payload.description

            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.db.expire_all()
        updated = self.repo.get_by_id(workflow.id)
        if updated is None:
            raise NotFoundError(f"Workflow '{workflow_id}' was not found.")
        return _to_workflow_detail_response(updated)

    def archive_workflow(self, workflow_id: uuid.UUID) -> WorkflowResponse:
        """Archive a workflow instead of deleting it destructively."""
        workflow = self.repo.get_by_id(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow '{workflow_id}' was not found.")

        try:
            workflow.status = WorkflowStatus.ARCHIVED.value
            sched = self.db.scalar(
                select(WorkflowSchedule).where(WorkflowSchedule.workflow_id == workflow.id)
            )
            if sched is not None:
                sched.status = ScheduleStatus.DISABLED.value
                if self.scheduler_manager is not None:
                    self.scheduler_manager.unregister_schedule(sched.id)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        archived = self.repo.get_by_id(workflow.id)
        if archived is None:
            raise NotFoundError(f"Workflow '{workflow_id}' was not found.")
        return _to_workflow_response(archived)

    def list_workflow_versions(
        self,
        *,
        workflow_id: uuid.UUID,
        limit: int,
        offset: int,
    ) -> PaginatedWorkflowVersionListResponse:
        """List immutable versions for a workflow."""
        workflow = self.repo.get_by_id(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow '{workflow_id}' was not found.")

        items, total = self.repo.list_versions(
            workflow_id=workflow_id,
            limit=limit,
            offset=offset,
        )
        return PaginatedWorkflowVersionListResponse(
            items=[WorkflowVersionResponse.model_validate(v) for v in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_workflow_version(
        self,
        *,
        workflow_id: uuid.UUID,
        version_id: uuid.UUID,
    ) -> WorkflowVersionResponse:
        """Retrieve a specific immutable workflow version."""
        version = self.db.get(WorkflowVersion, version_id)
        if version is None or version.workflow_id != workflow_id:
            raise NotFoundError(
                f"Workflow version '{version_id}' not found for workflow '{workflow_id}'."
            )
        return WorkflowVersionResponse.model_validate(version)

    def apply_new_version_definition(
        self,
        *,
        workflow_id: uuid.UUID,
        expected_base_version_id: uuid.UUID | None,
        new_definition: WorkflowDefinition,
        executable_changed: bool = True,
    ) -> WorkflowDetailResponse:
        """Transactionally append a new immutable version and enforce schedule safety."""
        workflow = self.repo.get_by_id(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow '{workflow_id}' was not found.")
        if workflow.status == WorkflowStatus.ARCHIVED.value:
            raise ConflictError("Archived workflows cannot be modified.")
        if (
            expected_base_version_id is not None
            and workflow.current_version_id != expected_base_version_id
        ):
            raise ConflictError(
                "Workflow has been modified since this proposal was generated; "
                "please preview again against the current version."
            )

        incoming_def = new_definition.model_dump(mode="json")
        try:
            workflow.name = new_definition.name
            workflow.description = new_definition.description
            next_version = self.repo.get_max_version_number(workflow.id) + 1
            self.repo.add_version(
                workflow=workflow,
                version_number=next_version,
                definition=incoming_def,
            )
            if executable_changed:
                if workflow.status == WorkflowStatus.ACTIVE.value:
                    workflow.status = WorkflowStatus.PAUSED.value
                sched = self.db.scalar(
                    select(WorkflowSchedule).where(WorkflowSchedule.workflow_id == workflow.id)
                )
                if sched is not None and sched.status != ScheduleStatus.DISABLED.value:
                    sched.status = ScheduleStatus.DISABLED.value
                    if self.scheduler_manager is not None:
                        self.scheduler_manager.unregister_schedule(sched.id)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.db.expire_all()
        updated = self.repo.get_by_id(workflow.id)
        if updated is None:
            raise NotFoundError(f"Workflow '{workflow_id}' was not found.")
        return _to_workflow_detail_response(updated)
