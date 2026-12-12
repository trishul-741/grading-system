"""Persist immutable, authorized grade releases.

Revision ID: c81b27e5d904
Revises: f12c9a73b5e1
"""

from alembic import op
import sqlalchemy as sa


revision = "c81b27e5d904"
down_revision = "f12c9a73b5e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_final_grade_identity",
        "final_grades",
        ["id", "assignment_id", "submission_id"],
    )
    op.create_table(
        "grade_releases",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("final_grade_id", sa.UUID(), nullable=False),
        sa.Column("assignment_id", sa.UUID(), nullable=False),
        sa.Column("submission_id", sa.UUID(), nullable=False),
        sa.Column("released_by_id", sa.UUID(), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("release_policy_version", sa.String(length=64), nullable=False),
        sa.Column("feedback_policy_version", sa.String(length=64), nullable=False),
        sa.Column("feedback_snapshot", sa.JSON(), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("eligibility_snapshot", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "length(release_policy_version) BETWEEN 1 AND 64",
            name="ck_grade_release_policy_version",
        ),
        sa.CheckConstraint(
            "length(feedback_policy_version) BETWEEN 1 AND 64",
            name="ck_grade_release_feedback_version",
        ),
        sa.CheckConstraint(
            "length(request_fingerprint) = 64",
            name="ck_grade_release_request_fingerprint",
        ),
        sa.CheckConstraint(
            "length(CAST(feedback_snapshot AS TEXT)) <= 8192"
            " AND length(CAST(eligibility_snapshot AS TEXT)) <= 16384",
            name="ck_grade_release_snapshot_sizes",
        ),
        sa.ForeignKeyConstraint(
            ["final_grade_id", "assignment_id", "submission_id"],
            ["final_grades.id", "final_grades.assignment_id", "final_grades.submission_id"],
            ondelete="RESTRICT",
            name="fk_grade_release_final_grade_identity",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id", "submission_id"],
            ["submissions.assignment_id", "submissions.id"],
            ondelete="RESTRICT",
            name="fk_grade_release_submission_identity",
        ),
        sa.ForeignKeyConstraint(
            ["released_by_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("final_grade_id", name="uq_grade_release_final_grade"),
        sa.UniqueConstraint("submission_id", name="uq_grade_release_submission"),
    )
    op.create_index(
        "ix_grade_releases_assignment_released_at",
        "grade_releases",
        ["assignment_id", "released_at"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """CREATE FUNCTION grading_grade_release_immutable()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Grade releases are immutable.'
                    USING ERRCODE = '23514';
            END;
            $$"""
        )
        op.execute(
            "CREATE TRIGGER immutable_grade_releases "
            "BEFORE UPDATE OR DELETE ON grade_releases "
            "FOR EACH ROW EXECUTE FUNCTION grading_grade_release_immutable()"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER immutable_grade_releases ON grade_releases")
        op.execute("DROP FUNCTION grading_grade_release_immutable()")
    op.drop_index("ix_grade_releases_assignment_released_at", table_name="grade_releases")
    op.drop_table("grade_releases")
    op.drop_constraint("uq_final_grade_identity", "final_grades", type_="unique")
