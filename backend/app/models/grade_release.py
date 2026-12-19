"""Immutable records of authorized publication of finalized grades."""

import uuid

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class GradeRelease(Base):
    __tablename__ = "grade_releases"
    __table_args__ = (
        CheckConstraint(
            "length(release_policy_version) BETWEEN 1 AND 64",
            name="ck_grade_release_policy_version",
        ),
        CheckConstraint(
            "length(feedback_policy_version) BETWEEN 1 AND 64",
            name="ck_grade_release_feedback_version",
        ),
        CheckConstraint(
            "length(request_fingerprint) = 64",
            name="ck_grade_release_request_fingerprint",
        ),
        CheckConstraint(
            "length(CAST(feedback_snapshot AS TEXT)) <= 8192"
            " AND length(CAST(eligibility_snapshot AS TEXT)) <= 16384",
            name="ck_grade_release_snapshot_sizes",
        ),
        UniqueConstraint("final_grade_id", name="uq_grade_release_final_grade"),
        UniqueConstraint("submission_id", name="uq_grade_release_submission"),
        ForeignKeyConstraint(
            ["final_grade_id", "assignment_id", "submission_id"],
            ["final_grades.id", "final_grades.assignment_id", "final_grades.submission_id"],
            ondelete="RESTRICT",
            name="fk_grade_release_final_grade_identity",
        ),
        ForeignKeyConstraint(
            ["assignment_id", "submission_id"],
            ["submissions.assignment_id", "submissions.id"],
            ondelete="RESTRICT",
            name="fk_grade_release_submission_identity",
        ),
        Index("ix_grade_releases_assignment_released_at", "assignment_id", "released_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    final_grade_id = Column(UUID(as_uuid=True), nullable=False)
    assignment_id = Column(UUID(as_uuid=True), nullable=False)
    submission_id = Column(UUID(as_uuid=True), nullable=False)
    released_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    released_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    release_policy_version = Column(String(64), nullable=False)
    feedback_policy_version = Column(String(64), nullable=False)
    feedback_snapshot = Column(JSON, nullable=False)
    request_fingerprint = Column(String(64), nullable=False)
    eligibility_snapshot = Column(JSON, nullable=False)


@event.listens_for(GradeRelease, "before_update")
@event.listens_for(GradeRelease, "before_delete")
def prevent_grade_release_mutation(_mapper, _connection, _target):
    raise ValueError("Grade releases are immutable.")
