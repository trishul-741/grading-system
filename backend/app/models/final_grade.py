"""Immutable, point-in-time final-grade records."""

import uuid

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class FinalGrade(Base):
    __tablename__ = "final_grades"
    __table_args__ = (
        CheckConstraint(
            "final_percentage >= 0 AND final_percentage <= 100",
            name="ck_final_grade_percentage_range",
        ),
        CheckConstraint(
            "objective_run_id IS NOT NULL OR llm_run_id IS NOT NULL",
            name="ck_final_grade_has_selected_run",
        ),
        CheckConstraint(
            "configuration_version >= 1",
            name="ck_final_grade_configuration_version",
        ),
        CheckConstraint(
            "length(configuration_sha256) = 64",
            name="ck_final_grade_configuration_hash",
        ),
        CheckConstraint(
            "length(request_fingerprint) = 64",
            name="ck_final_grade_request_fingerprint",
        ),
        CheckConstraint(
            "length(CAST(component_breakdown AS TEXT)) <= 65536"
            " AND length(CAST(evidence_snapshot AS TEXT)) <= 32768"
            " AND length(CAST(human_review_snapshot AS TEXT)) <= 32768",
            name="ck_final_grade_snapshot_sizes",
        ),
        UniqueConstraint("submission_id", name="uq_final_grade_submission"),
        UniqueConstraint(
            "id",
            "assignment_id",
            "submission_id",
            name="uq_final_grade_identity",
        ),
        ForeignKeyConstraint(
            ["assignment_id", "submission_id"],
            ["submissions.assignment_id", "submissions.id"],
            ondelete="RESTRICT",
            name="fk_final_grade_submission_assignment",
        ),
        ForeignKeyConstraint(
            ["objective_run_id", "assignment_id", "submission_id"],
            [
                "objective_grading_runs.id",
                "objective_grading_runs.assignment_id",
                "objective_grading_runs.submission_id",
            ],
            ondelete="RESTRICT",
            name="fk_final_grade_objective_run_identity",
        ),
        ForeignKeyConstraint(
            ["llm_run_id", "assignment_id", "submission_id"],
            [
                "llm_grading_runs.id",
                "llm_grading_runs.assignment_id",
                "llm_grading_runs.submission_id",
            ],
            ondelete="RESTRICT",
            name="fk_final_grade_llm_run_identity",
        ),
        ForeignKeyConstraint(
            ["approval_id", "assignment_id", "configuration_version"],
            [
                "grade_aggregation_approvals.id",
                "grade_aggregation_approvals.assignment_id",
                "grade_aggregation_approvals.configuration_version",
            ],
            ondelete="RESTRICT",
            name="fk_final_grade_approval_identity",
        ),
        Index(
            "ix_final_grades_assignment_submission",
            "assignment_id",
            "submission_id",
        ),
        Index("ix_final_grades_finalized_at", "finalized_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("assignments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    submission_id = Column(
        UUID(as_uuid=True),
        ForeignKey("submissions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    final_percentage = Column(Numeric(5, 2), nullable=False)
    objective_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("objective_grading_runs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    llm_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("llm_grading_runs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    approval_id = Column(
        UUID(as_uuid=True),
        ForeignKey("grade_aggregation_approvals.id", ondelete="RESTRICT"),
        nullable=False,
    )
    configuration_version = Column(Integer, nullable=False)
    configuration_sha256 = Column(String(64), nullable=False)
    aggregation_policy_version = Column(String(64), nullable=False)
    evidence_contract_version = Column(String(64), nullable=False)
    component_breakdown = Column(JSON, nullable=False)
    evidence_snapshot = Column(JSON, nullable=False)
    human_review_snapshot = Column(JSON, nullable=False)
    request_fingerprint = Column(String(64), nullable=False)
    finalized_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    finalized_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


@event.listens_for(FinalGrade, "before_update")
@event.listens_for(FinalGrade, "before_delete")
def prevent_final_grade_mutation(_mapper, _connection, _target):
    raise ValueError("Final grades are immutable.")
