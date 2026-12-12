"""Persist provider attempts, quota cooldowns and retry scheduling.

Revision ID: a61d7e2c9f40
Revises: c81b27e5d904
"""

from alembic import op
import sqlalchemy as sa


revision = "a61d7e2c9f40"
down_revision = "c81b27e5d904"
branch_labels = None
depends_on = None


def upgrade():
    for column in (
        sa.Column("identity_key", sa.String(64)),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("retry_deadline_at", sa.DateTime(timezone=True)),
        sa.Column("provider_attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("validation_failure_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failure_kind", sa.String(16)),
        sa.Column("quota_snapshot", sa.JSON()),
    ):
        op.add_column("llm_grading_runs", column)
    op.execute(sa.text("UPDATE llm_grading_runs SET retry_deadline_at = queued_at + INTERVAL '172800 seconds' "
                       "WHERE status IN ('QUEUED', 'RUNNING')"))
    op.create_index("ix_llm_grading_runs_next_attempt_at", "llm_grading_runs", ["next_attempt_at"])
    op.create_index("uq_llm_success_identity", "llm_grading_runs", ["identity_key"], unique=True,
                    postgresql_where=sa.text("status = 'COMPLETED' AND identity_key IS NOT NULL"),
                    sqlite_where=sa.text("status = 'COMPLETED' AND identity_key IS NOT NULL"))
    op.create_table(
        "llm_provider_attempts",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("run_id", sa.UUID(), sa.ForeignKey("llm_grading_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("error_category", sa.String(64)),
        sa.Column("error_message", sa.String(256)),
        sa.Column("http_status", sa.Integer()),
        sa.Column("retryable", sa.Boolean()),
        sa.Column("retry_after_seconds", sa.Numeric(16, 3)),
        sa.Column("request_id", sa.String(128)),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("token_usage", sa.JSON()),
        sa.Column("quota_snapshot", sa.JSON()),
        sa.Column("response_sha256", sa.String(64)),
        sa.UniqueConstraint("run_id", "number", name="uq_llm_provider_attempt_number"),
    )
    op.create_index("ix_llm_provider_attempts_run_id", "llm_provider_attempts", ["run_id"])
    op.create_table(
        "llm_provider_quotas",
        sa.Column("scope_key", sa.String(64), primary_key=True),
        sa.Column("blocked_until", sa.DateTime(timezone=True)),
        sa.Column("observed_at", sa.DateTime(timezone=True)),
        sa.Column("quota_snapshot", sa.JSON()),
    )


def downgrade():
    op.drop_table("llm_provider_quotas")
    op.drop_table("llm_provider_attempts")
    op.drop_index("uq_llm_success_identity", table_name="llm_grading_runs")
    op.drop_index("ix_llm_grading_runs_next_attempt_at", table_name="llm_grading_runs")
    for name in ("quota_snapshot", "failure_kind", "validation_failure_count", "provider_attempt_count",
                 "retry_deadline_at", "next_attempt_at", "identity_key"):
        op.drop_column("llm_grading_runs", name)
