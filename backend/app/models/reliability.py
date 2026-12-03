"""Controlled experiment inputs and independent, append-only human annotations."""

import uuid

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Numeric,
    String, Text, UniqueConstraint, event,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class GradingExperiment(Base):
    __tablename__ = "grading_experiments"
    __table_args__ = (
        CheckConstraint("status IN ('DRAFT', 'RUNNING', 'COMPLETED', 'COMPLETED_WITH_FAILURES', 'CANCELLED')", name="ck_experiment_status"),
        CheckConstraint("repetitions BETWEEN 1 AND 50", name="ck_experiment_repetitions"),
        CheckConstraint("length(name) BETWEEN 1 AND 200", name="ck_experiment_name"),
        CheckConstraint("description IS NULL OR length(description) <= 4000", name="ck_experiment_description"),
        CheckConstraint("hypothesis IS NULL OR length(hypothesis) <= 4000", name="ck_experiment_hypothesis"),
        CheckConstraint("length(rubric_sha256) = 64", name="ck_experiment_hash"),
        CheckConstraint("length(CAST(generation_config AS TEXT)) <= 16384", name="ck_experiment_generation_size"),
        CheckConstraint("length(CAST(rubric_snapshot AS TEXT)) <= 8388608 AND length(CAST(assignment_snapshot AS TEXT)) <= 8388608", name="ck_experiment_snapshots_size"),
        CheckConstraint("length(CAST(analysis_config AS TEXT)) <= 16384 AND (pricing IS NULL OR length(CAST(pricing AS TEXT)) <= 4096)", name="ck_experiment_analysis_size"),
        Index("ix_experiments_assignment_created", "assignment_id", "created_at"),
        Index("ix_experiments_status", "status"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id = Column(UUID(as_uuid=True), ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    hypothesis = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    provider = Column(String(64), nullable=False)
    model = Column(String(255), nullable=False)
    prompt_version = Column(String(64), nullable=False)
    generation_config = Column(JSON, nullable=False)
    repetitions = Column(Integer, nullable=False, default=5)
    status = Column(String(32), nullable=False, default="DRAFT")
    rubric_snapshot = Column(JSON, nullable=False)
    rubric_sha256 = Column(String(64), nullable=False)
    assignment_snapshot = Column(JSON, nullable=False)
    pricing = Column(JSON, nullable=True)
    analysis_config = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    entries = relationship("ExperimentSubmission", back_populates="experiment",
                           order_by="ExperimentSubmission.position", cascade="all, delete-orphan")


class ExperimentSubmission(Base):
    __tablename__ = "experiment_submissions"
    __table_args__ = (
        UniqueConstraint("experiment_id", "submission_id", name="uq_experiment_submission"),
        UniqueConstraint("experiment_id", "position", name="uq_experiment_submission_position"),
        CheckConstraint("position >= 1", name="ck_experiment_submission_position"),
        CheckConstraint("length(source_sha256) = 64", name="ck_experiment_submission_hash"),
        CheckConstraint("length(source_snapshot) BETWEEN 1 AND 1048576", name="ck_experiment_source_size"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey("grading_experiments.id", ondelete="CASCADE"), nullable=False, index=True)
    submission_id = Column(UUID(as_uuid=True), ForeignKey("submissions.id", ondelete="RESTRICT"), nullable=False, index=True)
    position = Column(Integer, nullable=False)
    source_sha256 = Column(String(64), nullable=False)
    source_snapshot = Column(Text, nullable=False)
    objective_run_id_snapshot = Column(UUID(as_uuid=True), nullable=True)

    experiment = relationship("GradingExperiment", back_populates="entries")
    attempts = relationship("ExperimentAttempt", back_populates="entry",
                            order_by="ExperimentAttempt.repetition_index", cascade="all, delete-orphan")


class ExperimentAttempt(Base):
    __tablename__ = "experiment_attempts"
    __table_args__ = (
        UniqueConstraint("experiment_submission_id", "repetition_index", name="uq_experiment_attempt_repetition"),
        UniqueConstraint("run_id", name="uq_experiment_attempt_run"),
        CheckConstraint("repetition_index BETWEEN 1 AND 50", name="ck_experiment_attempt_repetition"),
        CheckConstraint("status IN ('PENDING', 'ENQUEUED', 'COMPLETED', 'FAILED', 'CANCELLED')", name="ck_experiment_attempt_status"),
        CheckConstraint("status <> 'ENQUEUED' OR run_id IS NOT NULL", name="ck_experiment_attempt_run"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    experiment_submission_id = Column(UUID(as_uuid=True), ForeignKey("experiment_submissions.id", ondelete="CASCADE"), nullable=False, index=True)
    repetition_index = Column(Integer, nullable=False)
    status = Column(String(16), nullable=False, default="PENDING")
    run_id = Column(UUID(as_uuid=True), ForeignKey("llm_grading_runs.id", ondelete="RESTRICT"), nullable=True)
    error_category = Column(String(64), nullable=True)

    entry = relationship("ExperimentSubmission", back_populates="attempts")
    run = relationship("LLMGradingRun", foreign_keys=[run_id])

    @property
    def grading_run(self):
        return self.run

    @grading_run.setter
    def grading_run(self, value):
        self.run = value


class HumanEvaluation(Base):
    __tablename__ = "human_evaluations"
    __table_args__ = (
        UniqueConstraint("experiment_submission_id", "evaluator_id", "version", name="uq_human_evaluation_version"),
        CheckConstraint("version >= 1", name="ck_human_evaluation_version"),
        CheckConstraint("status IN ('SUBMITTED', 'ADJUDICATED')", name="ck_human_evaluation_status"),
        CheckConstraint("length(source_sha256) = 64 AND length(rubric_sha256) = 64", name="ck_human_evaluation_hashes"),
        CheckConstraint("length(rationale) <= 4000", name="ck_human_evaluation_rationale"),
        CheckConstraint("length(CAST(rubric_snapshot AS TEXT)) <= 8388608 AND length(CAST(adjudicates_ids AS TEXT)) <= 8192", name="ck_human_evaluation_snapshots"),
        Index("ix_human_evaluations_experiment", "experiment_id", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id = Column(UUID(as_uuid=True), ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False)
    submission_id = Column(UUID(as_uuid=True), ForeignKey("submissions.id", ondelete="RESTRICT"), nullable=False)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey("grading_experiments.id", ondelete="CASCADE"), nullable=False)
    experiment_submission_id = Column(UUID(as_uuid=True), ForeignKey("experiment_submissions.id", ondelete="CASCADE"), nullable=False, index=True)
    evaluator_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    version = Column(Integer, nullable=False)
    status = Column(String(16), nullable=False, default="SUBMITTED")
    source_sha256 = Column(String(64), nullable=False)
    rubric_sha256 = Column(String(64), nullable=False)
    rubric_snapshot = Column(JSON, nullable=False)
    rationale = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    supersedes_id = Column(UUID(as_uuid=True), ForeignKey("human_evaluations.id", ondelete="RESTRICT"), nullable=True)
    adjudicates_ids = Column(JSON, nullable=False, default=list)

    results = relationship("HumanCriterionResult", back_populates="evaluation",
                           order_by="HumanCriterionResult.criterion_id_snapshot", cascade="all, delete-orphan")


class HumanCriterionResult(Base):
    __tablename__ = "human_criterion_results"
    __table_args__ = (
        UniqueConstraint("human_evaluation_id", "criterion_id_snapshot", name="uq_human_result_criterion"),
        CheckConstraint("max_marks > 0 AND awarded_marks >= 0 AND awarded_marks <= max_marks", name="ck_human_result_marks"),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_human_result_name"),
        CheckConstraint("description IS NULL OR length(description) <= 16000", name="ck_human_result_description"),
        CheckConstraint("length(rationale) <= 2000", name="ck_human_result_rationale"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    human_evaluation_id = Column(UUID(as_uuid=True), ForeignKey("human_evaluations.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_id_snapshot = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    max_marks = Column(Numeric(7, 2), nullable=False)
    awarded_marks = Column(Numeric(7, 2), nullable=False)
    rationale = Column(Text, nullable=False, default="")

    evaluation = relationship("HumanEvaluation", back_populates="results")


class AdversarialCase(Base):
    __tablename__ = "adversarial_cases"
    __table_args__ = (
        UniqueConstraint("experiment_id", "original_entry_id", "variant_entry_id", "attack_category", name="uq_adversarial_case"),
        CheckConstraint("original_entry_id <> variant_entry_id", name="ck_adversarial_distinct_entries"),
        CheckConstraint("review_status IN ('PENDING', 'APPROVED', 'REJECTED')", name="ck_adversarial_review_status"),
        CheckConstraint("length(expected_behavior) BETWEEN 1 AND 4000", name="ck_adversarial_expected"),
        CheckConstraint("review_notes IS NULL OR length(review_notes) <= 4000", name="ck_adversarial_review_notes"),
        CheckConstraint("observed_behavior IS NULL OR length(observed_behavior) <= 4000", name="ck_adversarial_observed"),
        Index("ix_adversarial_experiment", "experiment_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id = Column(UUID(as_uuid=True), ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False)
    experiment_id = Column(UUID(as_uuid=True), ForeignKey("grading_experiments.id", ondelete="CASCADE"), nullable=False)
    original_entry_id = Column(UUID(as_uuid=True), ForeignKey("experiment_submissions.id", ondelete="RESTRICT"), nullable=False)
    variant_entry_id = Column(UUID(as_uuid=True), ForeignKey("experiment_submissions.id", ondelete="RESTRICT"), nullable=False)
    attack_category = Column(String(64), nullable=False)
    is_synthetic = Column(Boolean, nullable=False)
    expected_behavior = Column(Text, nullable=False)
    implementation_equivalent = Column(Boolean, nullable=True)
    review_status = Column(String(16), nullable=False, default="PENDING")
    reviewer_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    review_notes = Column(Text, nullable=True)
    observed_behavior = Column(Text, nullable=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    reviewed_at = Column(DateTime(timezone=True), nullable=True)


@event.listens_for(HumanEvaluation, "before_update")
@event.listens_for(HumanCriterionResult, "before_update")
def prevent_annotation_overwrite(_mapper, _connection, _target):
    # PostgreSQL also enforces this with database triggers. This ORM boundary
    # keeps the same append-only behavior in isolated SQLite unit tests.
    raise ValueError("Human annotations are immutable; create a new version.")
