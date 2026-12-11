"""Staff-scoped LLM enqueue/read operations; provider I/O belongs to the worker."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.auth.authorization import require_assignment_staff
from app.enums import AssignmentStatus, EvaluationType, ProgrammingLanguage
from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings, get_llm_grading_settings, validate_configuration
from app.llm_grading.prompt import PROMPT_VERSION, detect_adversarial_indicators
from app.models.llm_grading import LLMGradingRun
from app.models.final_grade import FinalGrade
from app.models.rubric import Rubric
from app.models.submission import Submission
from app.models.user import User
from app.reliability.config import generation_snapshot
from app.services.grading_configuration import lock_assignment_configuration


def _staff_submission(db: Session, assignment_id: UUID, submission_id: UUID,
                      actor: User, *, lock: bool = False):
    try:
        assignment = require_assignment_staff(db, assignment_id, actor)
    except HTTPException as exc:
        raise GradingError(exc.status_code, str(exc.detail)) from None
    if lock:
        assignment = lock_assignment_configuration(db, assignment_id)
    query = select(Submission).where(
        Submission.id == submission_id, Submission.assignment_id == assignment_id,
    ).execution_options(autoflush=False, populate_existing=True)
    if lock:
        query = query.with_for_update()
    submission = db.scalar(query)
    if submission is None:
        raise GradingError(404, "Submission not found")
    return assignment, submission


def _text(value: object, limit: int, label: str, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or "\x00" in value or len(value) > limit:
        raise GradingError(422, f"{label} is invalid or exceeds the configured limit")
    try:
        encoded = value.encode("utf-8")
    except UnicodeError:
        raise GradingError(422, f"{label} must be valid UTF-8") from None
    if len(encoded) > limit:
        raise GradingError(422, f"{label} exceeds the configured byte limit")
    return value


def _positive_decimal(value: object, maximum: Decimal, label: str) -> Decimal:
    try:
        number = Decimal(str(value))
        valid = number.is_finite() and 0 < number <= maximum and number == number.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        valid = False
    if not valid:
        raise GradingError(422, f"Rubric {label} must be positive, finite and within its supported range")
    return number


def build_grading_snapshot(db: Session, assignment, submission, settings: LLMGradingSettings) -> dict:
    """Reuse trusted assignment/rubric/source validation without queueing or committing."""
    assignment_id = assignment.id
    if assignment.status not in {AssignmentStatus.PUBLISHED, AssignmentStatus.CLOSED}:
        raise GradingError(409, "Only published or closed assignments can be graded")
    if submission.language != assignment.language or submission.language not in set(ProgrammingLanguage):
        raise GradingError(422, "Submission language must match a valid assignment language")
    source = _text(submission.source_code, settings.max_source_bytes, "Source code")
    if not source.strip():
        raise GradingError(422, "Submission source code is empty")
    criteria = list(db.scalars(select(Rubric).where(
        Rubric.assignment_id == assignment_id,
    ).order_by(Rubric.created_at.asc(), Rubric.id.asc()).limit(settings.max_criteria + 1)))
    if len(criteria) > settings.max_criteria:
        raise GradingError(422, "Rubric exceeds the configured criterion count")
    rubric_snapshot = []
    for criterion in criteria:
        if criterion.evaluation_type not in set(EvaluationType):
            raise GradingError(422, "Rubric contains an invalid evaluation type")
        if criterion.evaluation_type == EvaluationType.HYBRID:
            raise GradingError(422, "HYBRID criteria are unsupported: define the objective/LLM allocation policy before grading")
        marks = _positive_decimal(criterion.max_marks, Decimal("999.99"), "maximum marks")
        weight = _positive_decimal(criterion.weight, Decimal("100"), "weight")
        name = _text(criterion.criterion, 100, "Criterion name")
        if not name.strip():
            raise GradingError(422, "Criterion name must not be blank")
        description = _text(criterion.description, 16000, "Criterion description", optional=True)
        if criterion.evaluation_type == EvaluationType.LLM:
            rubric_snapshot.append({
                "criterion_id": str(criterion.id), "name": name, "description": description,
                "max_marks": format(marks, ".2f"), "weight": format(weight, ".2f"), "evaluation_type": "LLM",
            })
    if not rubric_snapshot:
        raise GradingError(422, "Assignment has no applicable LLM rubric criteria")
    assignment_snapshot = {
        "description": _text(assignment.description, settings.max_snapshot_bytes, "Assignment description"),
        "constraints": _text(assignment.constraints, settings.max_snapshot_bytes, "Assignment constraints", optional=True),
        "language": submission.language.value,
        "input_format": _text(assignment.input_format, settings.max_snapshot_bytes, "Input format", optional=True),
        "output_format": _text(assignment.output_format, settings.max_snapshot_bytes, "Output format", optional=True),
    }
    rubric_json = json.dumps(rubric_snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assignment_json = json.dumps(assignment_snapshot, sort_keys=True, ensure_ascii=False)
    if len(rubric_json.encode("utf-8")) + len(assignment_json.encode("utf-8")) > settings.max_snapshot_bytes:
        raise GradingError(422, "Grading snapshots exceed the configured total byte limit")
    return {"source": source, "rubric_snapshot": rubric_snapshot, "rubric_sha256": hashlib.sha256(rubric_json.encode("utf-8")).hexdigest(), "assignment_snapshot": assignment_snapshot, "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(), "language": submission.language.value}


def enqueue_llm_grading(db: Session, assignment_id: UUID, submission_id: UUID,
                        *, actor: User, settings: LLMGradingSettings | None = None) -> LLMGradingRun:
    try:
        assignment, submission = _staff_submission(db, assignment_id, submission_id, actor, lock=True)
        if db.scalar(select(FinalGrade.id).where(
            FinalGrade.assignment_id == assignment_id,
            FinalGrade.submission_id == submission_id,
        )) is not None:
            raise GradingError(409, "Finalized submissions cannot be graded again")
        settings = settings or get_llm_grading_settings()
        validate_configuration(settings)
        if db.scalar(select(LLMGradingRun.id).where(
            LLMGradingRun.submission_id == submission_id,
            LLMGradingRun.status.in_(["QUEUED", "RUNNING"]),
        )) is not None:
            raise GradingError(409, "An LLM grading run is already active for this submission")
        snapshot = build_grading_snapshot(db, assignment, submission, settings)
        snapshot["configuration_version"] = assignment.grading_config_version
        config = generation_snapshot(settings)
        identity_key = grading_identity(assignment_id, submission_id, snapshot, config)
        completed = list(db.scalars(select(LLMGradingRun).where(
            LLMGradingRun.submission_id == submission_id,
            LLMGradingRun.experiment_id.is_(None), LLMGradingRun.status == "COMPLETED",
            LLMGradingRun.source_sha256 == snapshot["source_sha256"],
            LLMGradingRun.rubric_sha256 == snapshot["rubric_sha256"],
            LLMGradingRun.configuration_version == assignment.grading_config_version,
        ).options(selectinload(LLMGradingRun.results))))
        for previous in completed:
            previous_snapshot = {"source_sha256": previous.source_sha256,
                                 "rubric_sha256": previous.rubric_sha256,
                                 "assignment_snapshot": previous.assignment_snapshot,
                                 "configuration_version": previous.configuration_version}
            if (previous.prompt_version == PROMPT_VERSION and previous.generation_config is not None
                    and grading_identity(assignment_id, submission_id, previous_snapshot,
                                         previous.generation_config) == identity_key):
                db.commit()
                return previous
        now = datetime.now(timezone.utc)
        run = LLMGradingRun(
            assignment_id=assignment_id, submission_id=submission_id, status="QUEUED",
            provider=settings.provider, model=settings.model, prompt_version=PROMPT_VERSION,
            generation_config=config, identity_key=identity_key,
            rubric_snapshot=snapshot["rubric_snapshot"], rubric_sha256=snapshot["rubric_sha256"],
            assignment_snapshot=snapshot["assignment_snapshot"], source_sha256=snapshot["source_sha256"],
            configuration_version=assignment.grading_config_version,
            language=snapshot["language"], queued_at=now,
            retry_deadline_at=now + timedelta(seconds=settings.retry_max_elapsed_seconds),
            validated_criterion_count=0, attempt_count=0,
            adversarial_indicators=detect_adversarial_indicators(snapshot["source"]),
        )
        run.results = []
        db.add(run)
        db.commit()
        db.refresh(run)
        list(run.results)
        return run
    except GradingError:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise GradingError(409, "An LLM grading request conflicted with another database operation; retry later") from None
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "LLM grading persistence is unavailable; retry later") from None


def grading_identity(assignment_id, submission_id, snapshot: dict, config: dict) -> str:
    generation = {name: config.get(name) for name in (
        "provider", "model", "base_url", "temperature", "max_output_tokens",
    )}
    values = {"assignment_id": str(assignment_id), "submission_id": str(submission_id),
              "source_sha256": snapshot["source_sha256"], "rubric_sha256": snapshot["rubric_sha256"],
              "assignment": snapshot["assignment_snapshot"], "prompt_version": PROMPT_VERSION,
              "configuration_version": snapshot.get("configuration_version", 0),
              "generation": generation}
    return hashlib.sha256(json.dumps(values, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def get_llm_grading_run(db: Session, assignment_id: UUID, submission_id: UUID,
                        run_id: UUID, *, actor: User) -> LLMGradingRun:
    return _read_run(db, assignment_id, submission_id, actor, run_id=run_id)


def get_latest_llm_grading_run(db: Session, assignment_id: UUID, submission_id: UUID,
                               *, actor: User) -> LLMGradingRun:
    return _read_run(db, assignment_id, submission_id, actor)


def _read_run(db: Session, assignment_id: UUID, submission_id: UUID, actor: User,
              *, run_id: UUID | None = None) -> LLMGradingRun:
    try:
        _staff_submission(db, assignment_id, submission_id, actor)
        query = select(LLMGradingRun).where(
            LLMGradingRun.assignment_id == assignment_id,
            LLMGradingRun.submission_id == submission_id,
        ).options(selectinload(LLMGradingRun.results), selectinload(LLMGradingRun.attempts)).execution_options(populate_existing=True)
        if run_id is not None:
            query = query.where(LLMGradingRun.id == run_id)
        else:
            query = query.order_by(LLMGradingRun.queued_at.desc(), LLMGradingRun.id.desc()).limit(1)
        run = db.scalar(query)
        if run is None:
            raise GradingError(404, "LLM grading run not found")
        return run
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "LLM grading persistence is unavailable; retry later") from None
