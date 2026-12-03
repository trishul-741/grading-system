"""Append-only live human-review submissions and lifecycle events."""

import uuid

from sqlalchemy import (
    JSON, CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Integer, String, Text, UniqueConstraint, event,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.database import Base


class EscalationReviewSubmission(Base):
    __tablename__ = "escalation_review_submissions"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('EVIDENCE_SUFFICIENT', 'EVIDENCE_INSUFFICIENT', 'INCONCLUSIVE')",
            name="ck_escalation_review_outcome",
        ),
        CheckConstraint(
            "length(trim(rationale)) BETWEEN 1 AND 4000",
            name="ck_escalation_review_rationale",
        ),
        CheckConstraint(
            "length(decision_contract_version) BETWEEN 1 AND 64",
            name="ck_escalation_review_contract_version",
        ),
        CheckConstraint(
            "length(CAST(criterion_ids AS TEXT)) <= 8192",
            name="ck_escalation_review_criteria_size",
        ),
        UniqueConstraint("case_id", name="uq_escalation_review_case"),
        UniqueConstraint(
            "id",
            "case_id",
            "reviewer_id",
            name="uq_escalation_review_id_case_reviewer",
        ),
        Index("ix_escalation_review_reviewer_created", "reviewer_id", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("escalation_cases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    selected_objective_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("objective_grading_runs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    selected_llm_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("llm_grading_runs.id", ondelete="RESTRICT"),
        nullable=True,
    )
    criterion_ids = Column(JSON, nullable=False)
    outcome = Column(String(32), nullable=False)
    rationale = Column(Text, nullable=False)
    decision_contract_version = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class EscalationReviewEvent(Base):
    __tablename__ = "escalation_review_events"
    __table_args__ = (
        CheckConstraint("sequence >= 1", name="ck_escalation_review_event_sequence"),
        CheckConstraint(
            "event_type IN ('ASSIGNED', 'IN_REVIEW', 'REVIEW_SUBMITTED', 'RESOLVED')",
            name="ck_escalation_review_event_type",
        ),
        CheckConstraint(
            "(event_type = 'REVIEW_SUBMITTED' AND review_submission_id IS NOT NULL)"
            " OR (event_type <> 'REVIEW_SUBMITTED' AND review_submission_id IS NULL)",
            name="ck_escalation_review_event_record",
        ),
        UniqueConstraint("case_id", "sequence", name="uq_escalation_review_event_sequence"),
        UniqueConstraint("case_id", "event_type", name="uq_escalation_review_event_type"),
        UniqueConstraint("review_submission_id", name="uq_escalation_review_event_submission"),
        ForeignKeyConstraint(
            ["review_submission_id", "case_id", "reviewer_id"],
            [
                "escalation_review_submissions.id",
                "escalation_review_submissions.case_id",
                "escalation_review_submissions.reviewer_id",
            ],
            ondelete="RESTRICT",
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("escalation_cases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sequence = Column(Integer, nullable=False)
    event_type = Column(String(32), nullable=False)
    actor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    review_submission_id = Column(
        UUID(as_uuid=True),
        nullable=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


@event.listens_for(EscalationReviewSubmission, "before_update")
@event.listens_for(EscalationReviewSubmission, "before_delete")
@event.listens_for(EscalationReviewEvent, "before_update")
@event.listens_for(EscalationReviewEvent, "before_delete")
def prevent_live_review_mutation(_mapper, _connection, _target):
    raise ValueError("Live review submissions and events are immutable.")
