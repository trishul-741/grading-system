"""Persist approved grade-aggregation mappings and configuration versions.

Revision ID: d21a6c8f4b30
Revises: b7d1c9a4e6f2
"""

from alembic import op
import sqlalchemy as sa


revision = "d21a6c8f4b30"
down_revision = "b7d1c9a4e6f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "assignments",
        sa.Column("grading_config_version", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        "ck_assignment_grading_config_version",
        "assignments",
        "grading_config_version >= 0",
    )
    for table, constraint_name in (
        ("objective_grading_runs", "ck_objective_run_configuration_version"),
        ("llm_grading_runs", "ck_llm_run_configuration_version"),
    ):
        op.add_column(
            table,
            sa.Column("configuration_version", sa.Integer(), server_default="0", nullable=False),
        )
        op.create_check_constraint(
            constraint_name,
            table,
            "configuration_version >= 0",
        )

    op.create_table(
        "grade_aggregation_approvals",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("assignment_id", sa.UUID(), nullable=False),
        sa.Column("configuration_version", sa.Integer(), nullable=False),
        sa.Column("configuration_sha256", sa.String(length=64), nullable=False),
        sa.Column("mapping_snapshot", sa.JSON(), nullable=False),
        sa.Column("semantic_non_overlap_confirmed", sa.Boolean(), nullable=False),
        sa.Column("policy_version", sa.String(length=64), nullable=False),
        sa.Column("approved_by_id", sa.UUID(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("configuration_version >= 1", name="ck_grade_approval_version"),
        sa.CheckConstraint("length(configuration_sha256) = 64", name="ck_grade_approval_configuration_hash"),
        sa.CheckConstraint("semantic_non_overlap_confirmed = true", name="ck_grade_approval_non_overlap_confirmation"),
        sa.CheckConstraint(
            "length(CAST(mapping_snapshot AS TEXT)) <= 262144",
            name="ck_grade_approval_mapping_size",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"], ["assignments.id"], ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_id"], ["users.id"], ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assignment_id",
            "configuration_version",
            name="uq_grade_approval_assignment_version",
        ),
    )
    op.create_index(
        "ix_grade_approval_assignment_version",
        "grade_aggregation_approvals",
        ["assignment_id", "configuration_version"],
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """CREATE FUNCTION grading_aggregation_approval_immutable()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Grade aggregation approvals are immutable.'
                    USING ERRCODE = '23514';
            END;
            $$"""
        )
        op.execute(
            "CREATE TRIGGER immutable_grade_aggregation_approvals "
            "BEFORE UPDATE OR DELETE ON grade_aggregation_approvals "
            "FOR EACH ROW EXECUTE FUNCTION grading_aggregation_approval_immutable()"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER immutable_grade_aggregation_approvals ON grade_aggregation_approvals")
        op.execute("DROP FUNCTION grading_aggregation_approval_immutable()")

    op.drop_index(
        "ix_grade_approval_assignment_version",
        table_name="grade_aggregation_approvals",
    )
    op.drop_table("grade_aggregation_approvals")

    for table, constraint_name in (
        ("objective_grading_runs", "ck_objective_run_configuration_version"),
        ("llm_grading_runs", "ck_llm_run_configuration_version"),
    ):
        op.drop_constraint(constraint_name, table, type_="check")
        op.drop_column(table, "configuration_version")
    op.drop_constraint(
        "ck_assignment_grading_config_version",
        "assignments",
        type_="check",
    )
    op.drop_column("assignments", "grading_config_version")
