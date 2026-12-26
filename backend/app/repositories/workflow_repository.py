"""SQLAlchemy repository for workflows and immutable workflow versions."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.workflow import Workflow, WorkflowStatus, WorkflowVersion


class WorkflowRepository:
    """Encapsulates parameterized database operations for workflows."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_workflow_with_version(
        self,
        *,
        name: str,
        description: str | None,
        definition: dict[str, Any],
    ) -> Workflow:
        """Create a draft workflow and its initial immutable version (v1)."""
        workflow = Workflow(
            name=name,
            description=description,
            status=WorkflowStatus.DRAFT.value,
        )
        self.db.add(workflow)
        self.db.flush()

        version_payload = dict(definition)
        version_payload["version"] = 1

        version = WorkflowVersion(
            workflow_id=workflow.id,
            version_number=1,
            definition=version_payload,
        )
        self.db.add(version)
        self.db.flush()

        workflow.current_version_id = version.id
        self.db.flush()
        self.db.refresh(workflow)
        return workflow

    def get_by_id(self, workflow_id: uuid.UUID) -> Workflow | None:
        """Fetch a workflow with its current version loaded."""
        stmt = (
            select(Workflow)
            .options(selectinload(Workflow.current_version))
            .where(Workflow.id == workflow_id)
        )
        return self.db.scalar(stmt)

    def list_workflows(
        self,
        *,
        limit: int,
        offset: int,
        status: WorkflowStatus | None = None,
        include_archived: bool = False,
    ) -> tuple[list[Workflow], int]:
        """Return paginated workflows and total count."""
        filters = []
        if status is not None:
            filters.append(Workflow.status == status.value)
        elif not include_archived:
            filters.append(Workflow.status != WorkflowStatus.ARCHIVED.value)

        count_stmt = select(func.count(Workflow.id)).where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)

        items_stmt = (
            select(Workflow)
            .options(selectinload(Workflow.current_version))
            .where(*filters)
            .order_by(Workflow.updated_at.desc(), Workflow.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self.db.scalars(items_stmt).all())
        return items, total

    def get_max_version_number(self, workflow_id: uuid.UUID) -> int:
        """Return the highest version number for a workflow, or 0 if none."""
        stmt = select(func.max(WorkflowVersion.version_number)).where(
            WorkflowVersion.workflow_id == workflow_id
        )
        return int(self.db.scalar(stmt) or 0)

    def add_version(
        self,
        *,
        workflow: Workflow,
        version_number: int,
        definition: dict[str, Any],
    ) -> WorkflowVersion:
        """Append a new immutable version and update workflow's current_version_id."""
        version_payload = dict(definition)
        version_payload["version"] = version_number

        version = WorkflowVersion(
            workflow_id=workflow.id,
            version_number=version_number,
            definition=version_payload,
        )
        self.db.add(version)
        self.db.flush()

        workflow.current_version_id = version.id
        self.db.flush()
        return version

    def list_versions(
        self,
        *,
        workflow_id: uuid.UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[WorkflowVersion], int]:
        """Return paginated immutable versions for a workflow, newest first."""
        count_stmt = select(func.count(WorkflowVersion.id)).where(
            WorkflowVersion.workflow_id == workflow_id
        )
        total = int(self.db.scalar(count_stmt) or 0)

        items_stmt = (
            select(WorkflowVersion)
            .where(WorkflowVersion.workflow_id == workflow_id)
            .order_by(WorkflowVersion.version_number.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self.db.scalars(items_stmt).all())
        return items, total
