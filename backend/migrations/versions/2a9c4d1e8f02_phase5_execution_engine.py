"""phase5_execution_engine

Revision ID: 2a9c4d1e8f02
Revises: 7cf8fc401731
Create Date: 2026-12-26 22:25:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2a9c4d1e8f02"
down_revision: str | Sequence[str] | None = "7cf8fc401731"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workflow_version_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_version_id", sa.Uuid(), nullable=False),
        sa.Column("approved_tools", sa.JSON(), nullable=False),
        sa.Column("approved_capabilities", sa.JSON(), nullable=False),
        sa.Column("approved_destinations", sa.JSON(), nullable=False),
        sa.Column("side_effect_boundaries", sa.JSON(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
            name=op.f("fk_workflow_version_approvals_workflow_id_workflows"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_version_id"],
            ["workflow_versions.id"],
            name=op.f("fk_workflow_version_approvals_workflow_version_id_workflow_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_version_approvals")),
    )
    with op.batch_alter_table("workflow_version_approvals", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_workflow_version_approvals_workflow_id"),
            ["workflow_id"],
            unique=False,
        )
        batch_op.create_index(
            "ix_workflow_version_approvals_version_id",
            ["workflow_version_id"],
            unique=False,
        )

    with op.batch_alter_table("workflow_runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("approval_id", sa.Uuid(), nullable=True))
        batch_op.add_column(
            sa.Column("idempotency_key", sa.String(length=128), nullable=True)
        )
        batch_op.add_column(
            sa.Column("idempotency_request_hash", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column("cancellation_requested_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(sa.Column("execution_metadata", sa.JSON(), nullable=True))
        batch_op.create_foreign_key(
            "fk_workflow_runs_approval_id_workflow_version_approvals",
            "workflow_version_approvals",
            ["approval_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_unique_constraint(
            "uq_workflow_runs_workflow_id_idempotency_key",
            ["workflow_id", "idempotency_key"],
        )

    with op.batch_alter_table("step_runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("tool_id", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("duration_ms", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("error_category", sa.String(length=64), nullable=True))
        batch_op.add_column(
            sa.Column("provider_request_id", sa.String(length=128), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("step_runs", schema=None) as batch_op:
        batch_op.drop_column("provider_request_id")
        batch_op.drop_column("error_category")
        batch_op.drop_column("duration_ms")
        batch_op.drop_column("tool_id")

    with op.batch_alter_table("workflow_runs", schema=None) as batch_op:
        batch_op.drop_constraint(
            "uq_workflow_runs_workflow_id_idempotency_key", type_="unique"
        )
        batch_op.drop_constraint(
            "fk_workflow_runs_approval_id_workflow_version_approvals", type_="foreignkey"
        )
        batch_op.drop_column("execution_metadata")
        batch_op.drop_column("cancellation_requested_at")
        batch_op.drop_column("idempotency_request_hash")
        batch_op.drop_column("idempotency_key")
        batch_op.drop_column("approval_id")

    with op.batch_alter_table("workflow_version_approvals", schema=None) as batch_op:
        batch_op.drop_index("ix_workflow_version_approvals_version_id")
        batch_op.drop_index(batch_op.f("ix_workflow_version_approvals_workflow_id"))

    op.drop_table("workflow_version_approvals")
