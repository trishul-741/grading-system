"""Add immutable, point-in-time final-grade records.

Revision ID: f12c9a73b5e1
Revises: d21a6c8f4b30
"""

from alembic import op
import sqlalchemy as sa


revision = "f12c9a73b5e1"
down_revision = "d21a6c8f4b30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_submission_assignment_id",
        "submissions",
        ["assignment_id", "id"],
    )
    op.create_unique_constraint(
        "uq_objective_run_identity",
        "objective_grading_runs",
        ["id", "assignment_id", "submission_id"],
    )
    op.create_unique_constraint(
        "uq_llm_run_identity",
        "llm_grading_runs",
        ["id", "assignment_id", "submission_id"],
    )
    op.create_unique_constraint(
        "uq_grade_approval_identity",
        "grade_aggregation_approvals",
        ["id", "assignment_id", "configuration_version"],
    )
    op.create_table(
        "final_grades",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("assignment_id", sa.UUID(), nullable=False),
        sa.Column("submission_id", sa.UUID(), nullable=False),
        sa.Column("final_percentage", sa.Numeric(5, 2), nullable=False),
        sa.Column("objective_run_id", sa.UUID(), nullable=True),
        sa.Column("llm_run_id", sa.UUID(), nullable=True),
        sa.Column("approval_id", sa.UUID(), nullable=False),
        sa.Column("configuration_version", sa.Integer(), nullable=False),
        sa.Column("configuration_sha256", sa.String(length=64), nullable=False),
        sa.Column("aggregation_policy_version", sa.String(length=64), nullable=False),
        sa.Column("evidence_contract_version", sa.String(length=64), nullable=False),
        sa.Column("component_breakdown", sa.JSON(), nullable=False),
        sa.Column("evidence_snapshot", sa.JSON(), nullable=False),
        sa.Column("human_review_snapshot", sa.JSON(), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("finalized_by_id", sa.UUID(), nullable=False),
        sa.Column("finalized_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "final_percentage >= 0 AND final_percentage <= 100",
            name="ck_final_grade_percentage_range",
        ),
        sa.CheckConstraint(
            "objective_run_id IS NOT NULL OR llm_run_id IS NOT NULL",
            name="ck_final_grade_has_selected_run",
        ),
        sa.CheckConstraint(
            "configuration_version >= 1",
            name="ck_final_grade_configuration_version",
        ),
        sa.CheckConstraint(
            "length(configuration_sha256) = 64",
            name="ck_final_grade_configuration_hash",
        ),
        sa.CheckConstraint(
            "length(request_fingerprint) = 64",
            name="ck_final_grade_request_fingerprint",
        ),
        sa.CheckConstraint(
            "length(CAST(component_breakdown AS TEXT)) <= 65536"
            " AND length(CAST(evidence_snapshot AS TEXT)) <= 32768"
            " AND length(CAST(human_review_snapshot AS TEXT)) <= 32768",
            name="ck_final_grade_snapshot_sizes",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"], ["assignments.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"], ["submissions.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["objective_run_id"], ["objective_grading_runs.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["llm_run_id"], ["llm_grading_runs.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["approval_id"], ["grade_aggregation_approvals.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["finalized_by_id"], ["users.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id", "submission_id"],
            ["submissions.assignment_id", "submissions.id"],
            ondelete="RESTRICT",
            name="fk_final_grade_submission_assignment",
        ),
        sa.ForeignKeyConstraint(
            ["objective_run_id", "assignment_id", "submission_id"],
            [
                "objective_grading_runs.id",
                "objective_grading_runs.assignment_id",
                "objective_grading_runs.submission_id",
            ],
            ondelete="RESTRICT",
            name="fk_final_grade_objective_run_identity",
        ),
        sa.ForeignKeyConstraint(
            ["llm_run_id", "assignment_id", "submission_id"],
            [
                "llm_grading_runs.id",
                "llm_grading_runs.assignment_id",
                "llm_grading_runs.submission_id",
            ],
            ondelete="RESTRICT",
            name="fk_final_grade_llm_run_identity",
        ),
        sa.ForeignKeyConstraint(
            ["approval_id", "assignment_id", "configuration_version"],
            [
                "grade_aggregation_approvals.id",
                "grade_aggregation_approvals.assignment_id",
                "grade_aggregation_approvals.configuration_version",
            ],
            ondelete="RESTRICT",
            name="fk_final_grade_approval_identity",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("submission_id", name="uq_final_grade_submission"),
    )
    op.create_index(
        "ix_final_grades_assignment_submission",
        "final_grades",
        ["assignment_id", "submission_id"],
    )
    op.create_index(
        "ix_final_grades_finalized_at",
        "final_grades",
        ["finalized_at"],
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """CREATE FUNCTION grading_final_grade_immutable()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Final grades are immutable.'
                    USING ERRCODE = '23514';
            END;
            $$"""
        )
        op.execute(
            "CREATE TRIGGER immutable_final_grades "
            "BEFORE UPDATE OR DELETE ON final_grades "
            "FOR EACH ROW EXECUTE FUNCTION grading_final_grade_immutable()"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER immutable_final_grades ON final_grades")
        op.execute("DROP FUNCTION grading_final_grade_immutable()")

    op.drop_index("ix_final_grades_finalized_at", table_name="final_grades")
    op.drop_index("ix_final_grades_assignment_submission", table_name="final_grades")
    op.drop_table("final_grades")
    op.drop_constraint("uq_grade_approval_identity", "grade_aggregation_approvals", type_="unique")
    op.drop_constraint("uq_llm_run_identity", "llm_grading_runs", type_="unique")
    op.drop_constraint("uq_objective_run_identity", "objective_grading_runs", type_="unique")
    op.drop_constraint("uq_submission_assignment_id", "submissions", type_="unique")
