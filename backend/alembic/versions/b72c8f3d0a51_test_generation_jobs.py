"""Add durable reference-based test generation jobs.

Revision ID: b72c8f3d0a51
Revises: a61d7e2c9f40
"""

from alembic import op
import sqlalchemy as sa


revision = "b72c8f3d0a51"
down_revision = "a61d7e2c9f40"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "test_generation_jobs",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("assignment_id", sa.UUID(), sa.ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=False),
        sa.Column("input_snapshot", sa.JSON(), nullable=False),
        sa.Column("generation_config", sa.JSON(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.JSON(), nullable=False),
        sa.Column("generated_test_ids", sa.JSON(), nullable=False),
        sa.Column("skipped_duplicates", sa.Integer(), nullable=False),
        sa.Column("error_category", sa.String(64)),
        sa.Column("error_message", sa.String(512)),
        sa.Column("failure_kind", sa.String(16)),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("retry_deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claim_token", sa.UUID()),
        sa.UniqueConstraint("assignment_id", "request_id", name="uq_test_generation_request"),
        sa.CheckConstraint("status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')", name="ck_test_generation_status"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_test_generation_attempts"),
    )
    op.create_index("ix_test_generation_jobs_assignment_id", "test_generation_jobs", ["assignment_id"])
    op.create_index("ix_test_generation_jobs_next_attempt_at", "test_generation_jobs", ["next_attempt_at"])


def downgrade():
    op.drop_table("test_generation_jobs")
