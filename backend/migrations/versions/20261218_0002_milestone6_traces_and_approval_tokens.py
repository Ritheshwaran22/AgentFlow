"""Add Milestone 6 workflow traces and single-use approval tokens.

Revision ID: 0002_milestone6
Revises: 0001_initial
Create Date: 2026-12-18 14:25:00+05:30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_milestone6"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "used_approval_tokens",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("thread_id", sa.String(length=100), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("reviewer_id", sa.String(length=120), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index(
        "ix_used_approval_tokens_customer_id",
        "used_approval_tokens",
        ["customer_id"],
        unique=False,
    )
    op.create_index(
        "ix_used_approval_tokens_thread_id",
        "used_approval_tokens",
        ["thread_id"],
        unique=False,
    )

    op.create_table(
        "workflow_traces",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("thread_id", sa.String(length=100), nullable=False),
        sa.Column("customer_id", sa.String(length=64), nullable=False),
        sa.Column("node_transitions_json", sa.Text(), nullable=False),
        sa.Column("policy_outcome", sa.String(length=32), nullable=True),
        sa.Column("mcp_tool_calls_json", sa.Text(), nullable=False),
        sa.Column("approval_events_json", sa.Text(), nullable=False),
        sa.Column("execution_status", sa.String(length=32), nullable=True),
        sa.Column("total_latency_ms", sa.Float(), nullable=True),
        sa.Column("failure_info", sa.Text(), nullable=True),
        sa.Column("token_usage_json", sa.Text(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workflow_traces_correlation_id", "workflow_traces", ["correlation_id"], unique=False
    )
    op.create_index(
        "ix_workflow_traces_customer_id", "workflow_traces", ["customer_id"], unique=False
    )
    op.create_index(
        "ix_workflow_traces_thread_id", "workflow_traces", ["thread_id"], unique=False
    )


def downgrade() -> None:
    op.drop_table("workflow_traces")
    op.drop_table("used_approval_tokens")
