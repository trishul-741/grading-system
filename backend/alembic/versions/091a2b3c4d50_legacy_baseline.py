"""Create the legacy baseline before the historical empty revisions.

Existing versioned installations already have these tables and do not replay
this ancestor. Unversioned nonempty installations must be reconciled explicitly;
this migration deliberately does not silently skip existing tables.
"""
from alembic import op
import sqlalchemy as sa

revision = "091a2b3c4d50"
down_revision = None
branch_labels = None
depends_on = None


def identity():
    return sa.Column("id", sa.UUID(), primary_key=True)


def created():
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def assignment_id():
    return sa.Column("assignment_id", sa.UUID(), sa.ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False)


def language(name):
    return sa.Enum("CPP", "PYTHON", "JAVA", "C", "JAVASCRIPT", name=name)


def upgrade():
    op.create_table("users", identity(), sa.Column("name", sa.String(100), nullable=False),
                    sa.Column("email", sa.String(255), nullable=False),
                    sa.Column("password_hash", sa.String(), nullable=False),
                    sa.Column("role", sa.Enum("INSTRUCTOR", "TA", "STUDENT", "ADMIN", name="user_role"), nullable=False), created())
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table("assignments", identity(),
                    sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("title", sa.String(255), nullable=False), sa.Column("description", sa.Text(), nullable=False),
                    sa.Column("language", language("programming_language"), nullable=False),
                    sa.Column("constraints", sa.Text()), sa.Column("input_format", sa.Text()), sa.Column("output_format", sa.Text()),
                    sa.Column("status", sa.Enum("DRAFT", "PUBLISHED", "CLOSED", "ARCHIVED", name="assignment_status"), nullable=False),
                    created(), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("rubrics", identity(), assignment_id(), sa.Column("criterion", sa.String(100), nullable=False),
                    sa.Column("description", sa.Text()), sa.Column("max_marks", sa.Numeric(5, 2), nullable=False),
                    sa.Column("weight", sa.Numeric(5, 2), nullable=False),
                    sa.Column("evaluation_type", sa.Enum("TEST", "LLM", "HYBRID", name="evaluation_type"), nullable=False), created())
    op.create_table("test_cases", identity(), assignment_id(), sa.Column("input", sa.Text(), nullable=False),
                    sa.Column("expected_output", sa.Text(), nullable=False),
                    sa.Column("visibility", sa.Enum("PUBLIC", "HIDDEN", name="test_visibility"), nullable=False),
                    sa.Column("source", sa.Enum("INSTRUCTOR", "LLM", name="test_source"), nullable=False),
                    sa.Column("category", sa.Enum("NORMAL", "EDGE", "BOUNDARY", "STRESS", "ADVERSARIAL", name="test_category"), nullable=False),
                    sa.Column("status", sa.Enum("DRAFT", "VALIDATED", "APPROVED", "REJECTED", name="test_status"), nullable=False), created())
    op.create_table("reference_solutions", identity(), assignment_id(),
                    sa.Column("language", language("reference_language"), nullable=False),
                    sa.Column("source_code", sa.Text(), nullable=False), created(), sa.UniqueConstraint("assignment_id"))


def downgrade():
    for table in ("reference_solutions", "test_cases", "rubrics", "assignments", "users"):
        op.drop_table(table)
    for name in ("reference_language", "test_status", "test_category", "test_source", "test_visibility",
                 "evaluation_type", "assignment_status", "programming_language", "user_role"):
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
