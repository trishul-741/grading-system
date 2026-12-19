"""Independent, immutable-input LLM grading audit records.

The source remains on Submission; its hash fences changes. Rubric identifiers are
snapshots rather than foreign keys so rubric edits/deletion preserve the audit.
"""

import uuid

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer,
    Numeric, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class LLMGradingRun(Base):
    __tablename__ = "llm_grading_runs"
    __table_args__ = (
        CheckConstraint("status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')", name="ck_llm_run_status"),
        CheckConstraint("validated_criterion_count >= 0 AND attempt_count >= 0", name="ck_llm_run_counts"),
        CheckConstraint("length(source_sha256) = 64 AND length(rubric_sha256) = 64", name="ck_llm_run_hashes"),
        CheckConstraint("configuration_version >= 0", name="ck_llm_run_configuration_version"),
        CheckConstraint("request_duration_ms IS NULL OR request_duration_ms >= 0", name="ck_llm_run_duration"),
        CheckConstraint("llm_raw_score IS NULL OR llm_raw_score >= 0", name="ck_llm_run_raw_score"),
        CheckConstraint("llm_maximum_score IS NULL OR llm_maximum_score > 0", name="ck_llm_run_maximum_score"),
        CheckConstraint("llm_percentage IS NULL OR (llm_percentage >= 0 AND llm_percentage <= 100)", name="ck_llm_run_percentage"),
        CheckConstraint("(status = 'COMPLETED' AND llm_raw_score IS NOT NULL AND llm_maximum_score IS NOT NULL AND llm_percentage IS NOT NULL AND llm_raw_score <= llm_maximum_score AND validated_criterion_count > 0 AND completed_at IS NOT NULL) OR (status <> 'COMPLETED' AND llm_raw_score IS NULL AND llm_maximum_score IS NULL AND llm_percentage IS NULL)", name="ck_llm_run_score_state"),
        CheckConstraint("error_message IS NULL OR length(error_message) <= 256", name="ck_llm_run_error_size"),
        CheckConstraint("length(CAST(rubric_snapshot AS TEXT)) <= 8388608 AND length(CAST(assignment_snapshot AS TEXT)) <= 8388608", name="ck_llm_run_snapshot_size"),
        UniqueConstraint("id", "assignment_id", "submission_id", name="uq_llm_run_identity"),
        CheckConstraint("generation_config IS NULL OR length(CAST(generation_config AS TEXT)) <= 16384", name="ck_llm_run_generation_size"),
        Index("uq_llm_active_submission", "submission_id", unique=True,
              postgresql_where=text("status IN ('QUEUED', 'RUNNING')"),
              sqlite_where=text("status IN ('QUEUED', 'RUNNING')")),
        Index("ix_llm_runs_submission_queued", "submission_id", "queued_at"),
        Index("ix_llm_runs_status_queued", "status", "queued_at"),
        Index("uq_llm_success_identity", "identity_key", unique=True,
              postgresql_where=text("status = 'COMPLETED' AND identity_key IS NOT NULL"),
              sqlite_where=text("status = 'COMPLETED' AND identity_key IS NOT NULL")),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id = Column(UUID(as_uuid=True), ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False, index=True)
    submission_id = Column(UUID(as_uuid=True), ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey("grading_experiments.id", ondelete="RESTRICT", name="fk_llm_run_experiment"), nullable=True, index=True)
    generation_config = Column(JSON, nullable=True)
    status = Column(String(16), nullable=False, default="QUEUED")
    provider = Column(String(64), nullable=False)
    model = Column(String(255), nullable=False)
    prompt_version = Column(String(64), nullable=False)
    rubric_snapshot = Column(JSON, nullable=False)
    rubric_sha256 = Column(String(64), nullable=False)
    assignment_snapshot = Column(JSON, nullable=False)
    source_sha256 = Column(String(64), nullable=False)
    configuration_version = Column(Integer, nullable=False, default=0, server_default="0")
    language = Column(String(32), nullable=False)
    queued_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    validated_criterion_count = Column(Integer, nullable=False, default=0)
    error_category = Column(String(64), nullable=True)
    error_message = Column(String(256), nullable=True)
    provider_request_id = Column(String(128), nullable=True)
    request_duration_ms = Column(Integer, nullable=True)
    token_usage = Column(JSON, nullable=True)
    adversarial_indicators = Column(JSON, nullable=False, default=list)
    attempt_count = Column(Integer, nullable=False, default=0)
    claim_token = Column(UUID(as_uuid=True), nullable=True)
    identity_key = Column(String(64), nullable=True)
    next_attempt_at = Column(DateTime(timezone=True), nullable=True, index=True)
    retry_deadline_at = Column(DateTime(timezone=True), nullable=True)
    provider_attempt_count = Column(Integer, nullable=False, default=0, server_default="0")
    validation_failure_count = Column(Integer, nullable=False, default=0, server_default="0")
    failure_kind = Column(String(16), nullable=True)
    quota_snapshot = Column(JSON, nullable=True)
    llm_raw_score = Column(Numeric(14, 2), nullable=True)
    llm_maximum_score = Column(Numeric(14, 2), nullable=True)
    llm_percentage = Column(Numeric(7, 4), nullable=True)

    assignment = relationship("Assignment")
    submission = relationship("Submission")
    results = relationship("LLMCriterionResult", back_populates="grading_run",
                           order_by="LLMCriterionResult.position",
                           cascade="all, delete-orphan", passive_deletes=True)
    attempts = relationship("LLMProviderAttempt", order_by="LLMProviderAttempt.number",
                            cascade="all, delete-orphan", passive_deletes=True)


class LLMProviderAttempt(Base):
    __tablename__ = "llm_provider_attempts"
    __table_args__ = (UniqueConstraint("run_id", "number", name="uq_llm_provider_attempt_number"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id = Column(UUID(as_uuid=True), ForeignKey("llm_grading_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    number = Column(Integer, nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    outcome = Column(String(32), nullable=False, default="STARTED")
    error_category = Column(String(64), nullable=True)
    error_message = Column(String(256), nullable=True)
    http_status = Column(Integer, nullable=True)
    retryable = Column(Boolean, nullable=True)
    retry_after_seconds = Column(Numeric(16, 3), nullable=True)
    request_id = Column(String(128), nullable=True)
    duration_ms = Column(Integer, nullable=True)
    token_usage = Column(JSON, nullable=True)
    quota_snapshot = Column(JSON, nullable=True)
    response_sha256 = Column(String(64), nullable=True)


class LLMProviderQuota(Base):
    """Shared cooldown for workers using the same endpoint and credential."""
    __tablename__ = "llm_provider_quotas"

    scope_key = Column(String(64), primary_key=True)
    blocked_until = Column(DateTime(timezone=True), nullable=True)
    observed_at = Column(DateTime(timezone=True), nullable=True)
    quota_snapshot = Column(JSON, nullable=True)


class LLMCriterionResult(Base):
    __tablename__ = "llm_criterion_results"
    __table_args__ = (
        UniqueConstraint("run_id", "position", name="uq_llm_result_position"),
        UniqueConstraint("run_id", "criterion_id_snapshot", name="uq_llm_result_criterion"),
        CheckConstraint("position >= 0", name="ck_llm_result_position"),
        CheckConstraint("max_marks > 0 AND awarded_marks >= 0 AND awarded_marks <= max_marks", name="ck_llm_result_marks"),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_llm_result_name_size"),
        CheckConstraint("description IS NULL OR length(description) <= 16000", name="ck_llm_result_description_size"),
        CheckConstraint("length(explanation) BETWEEN 1 AND 4000", name="ck_llm_result_explanation_size"),
        CheckConstraint("length(CAST(evidence AS TEXT)) <= 65536", name="ck_llm_result_evidence_size"),
        CheckConstraint("length(CAST(suggestions AS TEXT)) <= 16384", name="ck_llm_result_suggestions_size"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id = Column(UUID(as_uuid=True), ForeignKey("llm_grading_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_id_snapshot = Column(UUID(as_uuid=True), nullable=False)
    position = Column(Integer, nullable=False)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    max_marks = Column(Numeric(7, 2), nullable=False)
    awarded_marks = Column(Numeric(7, 2), nullable=False)
    explanation = Column(Text, nullable=False)
    evidence = Column(JSON, nullable=False)
    suggestions = Column(JSON, nullable=False)
    evidence_sufficient = Column(Boolean, nullable=False)

    grading_run = relationship("LLMGradingRun", back_populates="results")
