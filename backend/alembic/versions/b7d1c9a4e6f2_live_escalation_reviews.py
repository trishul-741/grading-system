"""Add immutable live human-review submissions and lifecycle events.

Revision ID: b7d1c9a4e6f2
Revises: f31a9d8c2b74
"""

from alembic import op
import sqlalchemy as sa


revision = "b7d1c9a4e6f2"
down_revision = "f31a9d8c2b74"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "escalation_review_submissions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("case_id", sa.UUID(), nullable=False),
        sa.Column("reviewer_id", sa.UUID(), nullable=False),
        sa.Column("selected_objective_run_id", sa.UUID(), nullable=True),
        sa.Column("selected_llm_run_id", sa.UUID(), nullable=True),
        sa.Column("criterion_ids", sa.JSON(), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("decision_contract_version", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('EVIDENCE_SUFFICIENT', 'EVIDENCE_INSUFFICIENT', 'INCONCLUSIVE')",
            name="ck_escalation_review_outcome",
        ),
        sa.CheckConstraint(
            "length(trim(rationale)) BETWEEN 1 AND 4000",
            name="ck_escalation_review_rationale",
        ),
        sa.CheckConstraint(
            "length(decision_contract_version) BETWEEN 1 AND 64",
            name="ck_escalation_review_contract_version",
        ),
        sa.CheckConstraint(
            "length(CAST(criterion_ids AS TEXT)) <= 8192",
            name="ck_escalation_review_criteria_size",
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["escalation_cases.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"], ["users.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["selected_objective_run_id"],
            ["objective_grading_runs.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["selected_llm_run_id"],
            ["llm_grading_runs.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", name="uq_escalation_review_case"),
        sa.UniqueConstraint(
            "id",
            "case_id",
            "reviewer_id",
            name="uq_escalation_review_id_case_reviewer",
        ),
    )
    op.create_index(
        "ix_escalation_review_reviewer_created",
        "escalation_review_submissions",
        ["reviewer_id", "created_at"],
    )

    op.create_table(
        "escalation_review_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("case_id", sa.UUID(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=False),
        sa.Column("reviewer_id", sa.UUID(), nullable=False),
        sa.Column("review_submission_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("sequence >= 1", name="ck_escalation_review_event_sequence"),
        sa.CheckConstraint(
            "event_type IN ('ASSIGNED', 'IN_REVIEW', 'REVIEW_SUBMITTED', 'RESOLVED')",
            name="ck_escalation_review_event_type",
        ),
        sa.CheckConstraint(
            "(event_type = 'REVIEW_SUBMITTED' AND review_submission_id IS NOT NULL)"
            " OR (event_type <> 'REVIEW_SUBMITTED' AND review_submission_id IS NULL)",
            name="ck_escalation_review_event_record",
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["escalation_cases.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewer_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["review_submission_id", "case_id", "reviewer_id"],
            [
                "escalation_review_submissions.id",
                "escalation_review_submissions.case_id",
                "escalation_review_submissions.reviewer_id",
            ],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "sequence", name="uq_escalation_review_event_sequence"),
        sa.UniqueConstraint("case_id", "event_type", name="uq_escalation_review_event_type"),
        sa.UniqueConstraint("review_submission_id", name="uq_escalation_review_event_submission"),
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """CREATE FUNCTION grading_live_review_immutable()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Live review submissions and events are immutable.'
                    USING ERRCODE = '23514';
            END;
            $$"""
        )
        for table in ("escalation_review_submissions", "escalation_review_events"):
            op.execute(
                f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION grading_live_review_immutable()"
            )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER immutable_escalation_review_events ON escalation_review_events")
        op.execute("DROP TRIGGER immutable_escalation_review_submissions ON escalation_review_submissions")
        op.execute("DROP FUNCTION grading_live_review_immutable()")

    op.drop_table("escalation_review_events")
    op.drop_index(
        "ix_escalation_review_reviewer_created",
        table_name="escalation_review_submissions",
    )
    op.drop_table("escalation_review_submissions")
