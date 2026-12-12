"""Immutable approvals for trusted persisted grade-aggregation mappings."""

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    event,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.database import Base


class GradeAggregationApproval(Base):
    __tablename__ = "grade_aggregation_approvals"
    __table_args__ = (
        CheckConstraint("configuration_version >= 1", name="ck_grade_approval_version"),
        CheckConstraint(
            "length(configuration_sha256) = 64",
            name="ck_grade_approval_configuration_hash",
        ),
        CheckConstraint(
            "semantic_non_overlap_confirmed = true",
            name="ck_grade_approval_non_overlap_confirmation",
        ),
        CheckConstraint(
            "length(CAST(mapping_snapshot AS TEXT)) <= 262144",
            name="ck_grade_approval_mapping_size",
        ),
        UniqueConstraint(
            "assignment_id",
            "configuration_version",
            name="uq_grade_approval_assignment_version",
        ),
        UniqueConstraint(
            "id",
            "assignment_id",
            "configuration_version",
            name="uq_grade_approval_identity",
        ),
        Index(
            "ix_grade_approval_assignment_version",
            "assignment_id",
            "configuration_version",
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("assignments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    configuration_version = Column(Integer, nullable=False)
    configuration_sha256 = Column(String(64), nullable=False)
    mapping_snapshot = Column(JSON, nullable=False)
    semantic_non_overlap_confirmed = Column(Boolean, nullable=False)
    policy_version = Column(String(64), nullable=False)
    approved_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


@event.listens_for(GradeAggregationApproval, "before_update")
@event.listens_for(GradeAggregationApproval, "before_delete")
def prevent_grade_approval_mutation(_mapper, _connection, _target):
    raise ValueError("Grade aggregation approvals are immutable.")
