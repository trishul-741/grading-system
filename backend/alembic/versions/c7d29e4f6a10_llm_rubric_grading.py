"""Add independent LLM grading runs and immutable criterion evidence.

Revision ID: c7d29e4f6a10
Revises: b5e3a91c7d42
"""

from alembic import op
import sqlalchemy as sa


revision = "c7d29e4f6a10"
down_revision = "b5e3a91c7d42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "llm_grading_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("assignment_id", sa.UUID(), nullable=False),
        sa.Column("submission_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=False),
        sa.Column("rubric_snapshot", sa.JSON(), nullable=False),
        sa.Column("rubric_sha256", sa.String(64), nullable=False),
        sa.Column("assignment_snapshot", sa.JSON(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("language", sa.String(32), nullable=False),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("validated_criterion_count", sa.Integer(), nullable=False),
        sa.Column("error_category", sa.String(64), nullable=True),
        sa.Column("error_message", sa.String(256), nullable=True),
        sa.Column("provider_request_id", sa.String(128), nullable=True),
        sa.Column("request_duration_ms", sa.Integer(), nullable=True),
        sa.Column("token_usage", sa.JSON(), nullable=True),
        sa.Column("adversarial_indicators", sa.JSON(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("claim_token", sa.UUID(), nullable=True),
        sa.Column("llm_raw_score", sa.Numeric(14, 2), nullable=True),
        sa.Column("llm_maximum_score", sa.Numeric(14, 2), nullable=True),
        sa.Column("llm_percentage", sa.Numeric(7, 4), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["assignment_id"], ["assignments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["submissions.id"], ondelete="CASCADE"),
        sa.CheckConstraint("status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')", name="ck_llm_run_status"),
        sa.CheckConstraint("validated_criterion_count >= 0 AND attempt_count >= 0", name="ck_llm_run_counts"),
        sa.CheckConstraint("length(source_sha256) = 64 AND length(rubric_sha256) = 64", name="ck_llm_run_hashes"),
        sa.CheckConstraint("request_duration_ms IS NULL OR request_duration_ms >= 0", name="ck_llm_run_duration"),
        sa.CheckConstraint("llm_raw_score IS NULL OR llm_raw_score >= 0", name="ck_llm_run_raw_score"),
        sa.CheckConstraint("llm_maximum_score IS NULL OR llm_maximum_score > 0", name="ck_llm_run_maximum_score"),
        sa.CheckConstraint("llm_percentage IS NULL OR (llm_percentage >= 0 AND llm_percentage <= 100)", name="ck_llm_run_percentage"),
        sa.CheckConstraint("(status = 'COMPLETED' AND llm_raw_score IS NOT NULL AND llm_maximum_score IS NOT NULL AND llm_percentage IS NOT NULL AND llm_raw_score <= llm_maximum_score AND validated_criterion_count > 0 AND completed_at IS NOT NULL) OR (status <> 'COMPLETED' AND llm_raw_score IS NULL AND llm_maximum_score IS NULL AND llm_percentage IS NULL)", name="ck_llm_run_score_state"),
        sa.CheckConstraint("error_message IS NULL OR length(error_message) <= 256", name="ck_llm_run_error_size"),
        sa.CheckConstraint("length(CAST(rubric_snapshot AS TEXT)) <= 8388608 AND length(CAST(assignment_snapshot AS TEXT)) <= 8388608", name="ck_llm_run_snapshot_size"),
    )
    op.create_index("ix_llm_grading_runs_assignment_id", "llm_grading_runs", ["assignment_id"])
    active = sa.text("status IN ('QUEUED', 'RUNNING')")
    op.create_index("uq_llm_active_submission", "llm_grading_runs", ["submission_id"], unique=True,
                    postgresql_where=active, sqlite_where=active)
    op.create_index("ix_llm_runs_submission_queued", "llm_grading_runs", ["submission_id", "queued_at"])
    op.create_index("ix_llm_runs_status_queued", "llm_grading_runs", ["status", "queued_at"])
    op.create_table(
        "llm_criterion_results",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("criterion_id_snapshot", sa.UUID(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("max_marks", sa.Numeric(7, 2), nullable=False),
        sa.Column("awarded_marks", sa.Numeric(7, 2), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("suggestions", sa.JSON(), nullable=False),
        sa.Column("evidence_sufficient", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["run_id"], ["llm_grading_runs.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("run_id", "position", name="uq_llm_result_position"),
        sa.UniqueConstraint("run_id", "criterion_id_snapshot", name="uq_llm_result_criterion"),
        sa.CheckConstraint("position >= 0", name="ck_llm_result_position"),
        sa.CheckConstraint("max_marks > 0 AND awarded_marks >= 0 AND awarded_marks <= max_marks", name="ck_llm_result_marks"),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_llm_result_name_size"),
        sa.CheckConstraint("description IS NULL OR length(description) <= 16000", name="ck_llm_result_description_size"),
        sa.CheckConstraint("length(explanation) BETWEEN 1 AND 4000", name="ck_llm_result_explanation_size"),
        sa.CheckConstraint("length(CAST(evidence AS TEXT)) <= 65536", name="ck_llm_result_evidence_size"),
        sa.CheckConstraint("length(CAST(suggestions AS TEXT)) <= 16384", name="ck_llm_result_suggestions_size"),
    )
    op.create_index("ix_llm_criterion_results_run_id", "llm_criterion_results", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_llm_criterion_results_run_id", table_name="llm_criterion_results")
    op.drop_table("llm_criterion_results")
    op.drop_index("ix_llm_runs_status_queued", table_name="llm_grading_runs")
    op.drop_index("ix_llm_runs_submission_queued", table_name="llm_grading_runs")
    op.drop_index("uq_llm_active_submission", table_name="llm_grading_runs")
    op.drop_index("ix_llm_grading_runs_assignment_id", table_name="llm_grading_runs")
    op.drop_table("llm_grading_runs")
