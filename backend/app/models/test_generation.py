"""Durable instructor-requested test generation, separate from grading runs."""

import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


class TestGenerationJob(Base):
    __tablename__ = "test_generation_jobs"
    __table_args__ = (
        UniqueConstraint("assignment_id", "request_id", name="uq_test_generation_request"),
        CheckConstraint("status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')", name="ck_test_generation_status"),
        CheckConstraint("attempt_count >= 0", name="ck_test_generation_attempts"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id = Column(UUID(as_uuid=True), ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    request_id = Column(UUID(as_uuid=True), nullable=False)
    status = Column(String(16), nullable=False, default="QUEUED")
    prompt_version = Column(String(64), nullable=False)
    input_snapshot = Column(JSON, nullable=False)
    generation_config = Column(JSON, nullable=False)
    attempt_count = Column(Integer, nullable=False, default=0)
    attempts = Column(JSON, nullable=False, default=list)
    generated_test_ids = Column(JSON, nullable=False, default=list)
    skipped_duplicates = Column(Integer, nullable=False, default=0)
    error_category = Column(String(64))
    error_message = Column(String(512))
    failure_kind = Column(String(16))
    queued_at = Column(DateTime(timezone=True), nullable=False)
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    next_attempt_at = Column(DateTime(timezone=True), index=True)
    retry_deadline_at = Column(DateTime(timezone=True), nullable=False)
    claim_token = Column(UUID(as_uuid=True))
