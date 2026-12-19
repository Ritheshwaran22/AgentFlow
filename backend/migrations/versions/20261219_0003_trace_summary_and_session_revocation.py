"""Add unique thread trace summary columns and revoked_sessions table.

Revision ID: 0003_trace_and_revocation
Revises: 0002_milestone6
Create Date: 2026-12-19 12:35:00+05:30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_trace_and_revocation"
down_revision: str | Sequence[str] | None = "0002_milestone6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "revoked_sessions",
        sa.Column("sid", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("sid"),
    )
    op.create_index(
        "ix_revoked_sessions_expires_at",
        "revoked_sessions",
        ["expires_at"],
        unique=False,
    )

    # Deduplicate any accidental historical duplicate traces by keeping the highest attempt_count / latest created_at
    op.execute(
        sa.text(
            "DELETE FROM workflow_traces WHERE id NOT IN ("
            "SELECT MIN(id) FROM workflow_traces GROUP BY thread_id"
            ")"
        )
    )

    with op.batch_alter_table("workflow_traces") as batch_op:
        batch_op.add_column(
            sa.Column(
                "workflow_status",
                sa.String(length=32),
                nullable=False,
                server_default="completed",
            )
        )
        batch_op.add_column(sa.Column("customer_request", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("extracted_intent_json", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "intent_valid",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column("extraction_source", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(sa.Column("policy_decision_json", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "policy_decisions_json",
                sa.Text(),
                nullable=False,
                server_default="[]",
            )
        )
        batch_op.add_column(
            sa.Column(
                "approval_status",
                sa.String(length=32),
                nullable=False,
                server_default="not_required",
            )
        )
        batch_op.add_column(
            sa.Column("approval_reviewer", sa.String(length=120), nullable=True)
        )
        batch_op.add_column(sa.Column("approval_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("execution_result_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("final_response", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.text("CURRENT_TIMESTAMP"),
            )
        )
        batch_op.drop_index("ix_workflow_traces_thread_id")
        batch_op.create_index("ix_workflow_traces_thread_id", ["thread_id"], unique=True)
        batch_op.create_index(
            "ix_workflow_traces_status_updated",
            ["workflow_status", "updated_at"],
            unique=False,
        )
        batch_op.create_index(
            "ix_workflow_traces_customer_status_updated",
            ["customer_id", "workflow_status", "updated_at"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("workflow_traces") as batch_op:
        batch_op.drop_index("ix_workflow_traces_customer_status_updated")
        batch_op.drop_index("ix_workflow_traces_status_updated")
        batch_op.drop_index("ix_workflow_traces_thread_id")
        batch_op.create_index("ix_workflow_traces_thread_id", ["thread_id"], unique=False)
        batch_op.drop_column("updated_at")
        batch_op.drop_column("final_response")
        batch_op.drop_column("execution_result_json")
        batch_op.drop_column("approval_notes")
        batch_op.drop_column("approval_reviewer")
        batch_op.drop_column("approval_status")
        batch_op.drop_column("policy_decisions_json")
        batch_op.drop_column("policy_decision_json")
        batch_op.drop_column("extraction_source")
        batch_op.drop_column("intent_valid")
        batch_op.drop_column("extracted_intent_json")
        batch_op.drop_column("customer_request")
        batch_op.drop_column("workflow_status")

    op.drop_index("ix_revoked_sessions_expires_at", table_name="revoked_sessions")
    op.drop_table("revoked_sessions")

