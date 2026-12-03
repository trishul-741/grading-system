"""Persist immutable, assignment-scoped escalation cases and audit events.

Revision ID: f31a9d8c2b74
Revises: e8f4a6c2b901
"""

from alembic import op
import sqlalchemy as sa


revision = "f31a9d8c2b74"
down_revision = "e8f4a6c2b901"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "escalation_cases",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("assignment_id", sa.UUID(), nullable=False),
        sa.Column("submission_id", sa.UUID(), nullable=False),
        sa.Column("selected_objective_run_id", sa.UUID(), nullable=True),
        sa.Column("selected_llm_run_id", sa.UUID(), nullable=True),
        sa.Column("required_sources", sa.JSON(), nullable=False),
        sa.Column("required_criteria", sa.JSON(), nullable=False),
        sa.Column("evidence_outcome", sa.String(length=32), nullable=False),
        sa.Column("recommendation", sa.String(length=32), nullable=False),
        sa.Column("reason_codes", sa.JSON(), nullable=False),
        sa.Column("evidence_contract_version", sa.String(length=64), nullable=False),
        sa.Column("recommendation_contract_version", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'OPEN'"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "evidence_outcome = 'INSUFFICIENT_EVIDENCE'",
            name="ck_escalation_case_evidence_outcome",
        ),
        sa.CheckConstraint(
            "recommendation = 'HUMAN_REVIEW_CANDIDATE'",
            name="ck_escalation_case_recommendation",
        ),
        sa.CheckConstraint("status = 'OPEN'", name="ck_escalation_case_status"),
        sa.CheckConstraint("length(idempotency_key) = 64", name="ck_escalation_case_key"),
        sa.CheckConstraint(
            "length(CAST(required_sources AS TEXT)) <= 256"
            " AND length(CAST(required_criteria AS TEXT)) <= 8192"
            " AND length(CAST(reason_codes AS TEXT)) <= 8192",
            name="ck_escalation_case_decision_size",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"], ["assignments.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"], ["submissions.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["selected_objective_run_id"],
            ["objective_grading_runs.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["selected_llm_run_id"], ["llm_grading_runs.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_escalation_case_idempotency"),
    )
    op.create_index(
        "ix_escalation_cases_assignment_created",
        "escalation_cases",
        ["assignment_id", "created_at"],
    )
    op.create_index(
        "ix_escalation_cases_submission_created",
        "escalation_cases",
        ["submission_id", "created_at"],
    )

    op.create_table(
        "escalation_audit_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("escalation_case_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("event_type = 'CASE_CREATED'", name="ck_escalation_audit_event_type"),
        sa.ForeignKeyConstraint(
            ["escalation_case_id"],
            ["escalation_cases.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "escalation_case_id",
            "event_type",
            name="uq_escalation_audit_case_event",
        ),
    )
    op.create_index(
        "ix_escalation_audit_case_created",
        "escalation_audit_events",
        ["escalation_case_id", "created_at"],
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """CREATE FUNCTION grading_escalation_history_immutable()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Escalation cases and audit events are immutable.'
                    USING ERRCODE = '23514';
            END;
            $$"""
        )
        for table in ("escalation_cases", "escalation_audit_events"):
            op.execute(
                f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION grading_escalation_history_immutable()"
            )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER immutable_escalation_audit_events ON escalation_audit_events")
        op.execute("DROP TRIGGER immutable_escalation_cases ON escalation_cases")
        op.execute("DROP FUNCTION grading_escalation_history_immutable()")

    op.drop_index("ix_escalation_audit_case_created", table_name="escalation_audit_events")
    op.drop_table("escalation_audit_events")
    op.drop_index("ix_escalation_cases_submission_created", table_name="escalation_cases")
    op.drop_index("ix_escalation_cases_assignment_created", table_name="escalation_cases")
    op.drop_table("escalation_cases")
