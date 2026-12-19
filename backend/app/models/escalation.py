"""Persistent, immutable human-escalation cases and their audit events."""

import uuid

from sqlalchemy import (
    JSON, CheckConstraint, Column, DateTime, ForeignKey, Index, String,
    UniqueConstraint, event, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.database import Base


class EscalationCase(Base):
    __tablename__ = "escalation_cases"
    __table_args__ = (
        CheckConstraint(
            "evidence_outcome = 'INSUFFICIENT_EVIDENCE'",
            name="ck_escalation_case_evidence_outcome",
        ),
        CheckConstraint(
            "recommendation = 'HUMAN_REVIEW_CANDIDATE'",
            name="ck_escalation_case_recommendation",
        ),
        CheckConstraint("status = 'OPEN'", name="ck_escalation_case_status"),
        CheckConstraint("length(idempotency_key) = 64", name="ck_escalation_case_key"),
        CheckConstraint(
            "length(CAST(required_sources AS TEXT)) <= 256"
            " AND length(CAST(required_criteria AS TEXT)) <= 8192"
            " AND length(CAST(reason_codes AS TEXT)) <= 8192",
            name="ck_escalation_case_decision_size",
        ),
        UniqueConstraint("idempotency_key", name="uq_escalation_case_idempotency"),
        Index("ix_escalation_cases_assignment_created", "assignment_id", "created_at"),
        Index("ix_escalation_cases_submission_created", "submission_id", "created_at"),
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
    required_sources = Column(JSON, nullable=False)
    required_criteria = Column(JSON, nullable=False)
    evidence_outcome = Column(String(32), nullable=False)
    recommendation = Column(String(32), nullable=False)
    reason_codes = Column(JSON, nullable=False)
    evidence_contract_version = Column(String(64), nullable=False)
    recommendation_contract_version = Column(String(64), nullable=False)
    idempotency_key = Column(String(64), nullable=False)
    status = Column(
        String(16),
        nullable=False,
        default="OPEN",
        server_default=text("'OPEN'"),
    )
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class EscalationAuditEvent(Base):
    __tablename__ = "escalation_audit_events"
    __table_args__ = (
        CheckConstraint("event_type = 'CASE_CREATED'", name="ck_escalation_audit_event_type"),
        UniqueConstraint(
            "escalation_case_id",
            "event_type",
            name="uq_escalation_audit_case_event",
        ),
        Index("ix_escalation_audit_case_created", "escalation_case_id", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    escalation_case_id = Column(
        UUID(as_uuid=True),
        ForeignKey("escalation_cases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type = Column(String(32), nullable=False)
    actor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


@event.listens_for(EscalationCase, "before_update")
@event.listens_for(EscalationCase, "before_delete")
@event.listens_for(EscalationAuditEvent, "before_update")
@event.listens_for(EscalationAuditEvent, "before_delete")
def prevent_escalation_history_mutation(_mapper, _connection, _target):
    raise ValueError("Escalation cases and audit events are immutable.")
