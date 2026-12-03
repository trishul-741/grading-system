"""Authorized, append-only human references, independent of LLM grading results."""

from decimal import Decimal
import hashlib
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.auth.authorization import authenticated_actor, require_assignment_staff
from app.enums import UserRole
from app.grading.errors import GradingError
from app.models.reliability import (
    ExperimentSubmission, GradingExperiment, HumanCriterionResult, HumanEvaluation,
)
from app.models.user import User
from app.schemas.human_evaluation import AnnotationContext, HumanEvaluationCreate


def _context(db: Session, assignment_id: UUID, experiment_id: UUID, submission_id: UUID,
             actor: User, *, lock: bool = False):
    try:
        require_assignment_staff(db, assignment_id, actor)
        actor = authenticated_actor(db, actor)
    except HTTPException as exc:
        raise GradingError(exc.status_code, str(exc.detail)) from None
    experiment = db.scalar(select(GradingExperiment).where(
        GradingExperiment.id == experiment_id, GradingExperiment.assignment_id == assignment_id,
    ).execution_options(populate_existing=True))
    if experiment is None:
        raise GradingError(404, "Experiment not found")
    query = select(ExperimentSubmission).where(
        ExperimentSubmission.experiment_id == experiment_id,
        ExperimentSubmission.submission_id == submission_id,
    ).execution_options(populate_existing=True)
    if lock:
        query = query.with_for_update()
    entry = db.scalar(query)
    if entry is None:
        raise GradingError(404, "Experiment submission not found")
    rubric_json = json.dumps(experiment.rubric_snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    if (hashlib.sha256(entry.source_snapshot.encode("utf-8")).hexdigest() != entry.source_sha256
            or hashlib.sha256(rubric_json.encode("utf-8")).hexdigest() != experiment.rubric_sha256):
        raise GradingError(409, "Experiment input integrity check failed")
    return actor, experiment, entry


def get_annotation_context(db: Session, assignment_id: UUID, experiment_id: UUID,
                           submission_id: UUID, *, actor: User) -> AnnotationContext:
    try:
        _, experiment, entry = _context(db, assignment_id, experiment_id, submission_id, actor)
        # Do not query the model-run tables or include anyone's marks here.
        return AnnotationContext(
            experiment_id=experiment.id, experiment_submission_id=entry.id,
            assignment_id=assignment_id, submission_id=submission_id,
            source_code=entry.source_snapshot, source_sha256=entry.source_sha256,
            rubric_sha256=experiment.rubric_sha256, rubric_snapshot=experiment.rubric_snapshot,
            assignment_snapshot=experiment.assignment_snapshot,
            instructions="Evaluate the frozen source independently against each rubric criterion. Do not consult model grades or other evaluators before submitting. Corrections create a new annotation version.",
        )
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Human annotation persistence is unavailable") from None


def _validate_adjudication(db, actor, entry, experiment, data):
    ids = data.adjudicates_ids
    if data.status == "SUBMITTED":
        if ids:
            raise GradingError(422, "Only an adjudication may reference disagreement annotations")
        return
    if actor.role not in {UserRole.INSTRUCTOR, UserRole.ADMIN}:
        raise GradingError(403, "Instructor permission is required for adjudication")
    if len(ids) < 2 or len(ids) != len(set(ids)):
        raise GradingError(422, "Adjudication requires distinct annotations from at least two independent evaluators")
    references = list(db.scalars(select(HumanEvaluation).where(
        HumanEvaluation.id.in_(ids), HumanEvaluation.experiment_submission_id == entry.id,
        HumanEvaluation.status == "SUBMITTED", HumanEvaluation.source_sha256 == entry.source_sha256,
        HumanEvaluation.rubric_sha256 == experiment.rubric_sha256,
    )))
    if len(references) != len(ids) or len({item.evaluator_id for item in references}) != len(references):
        raise GradingError(422, "Adjudication references must be compatible independent human annotations")
    # Resolving an obsolete annotation version could silently ignore a correction.
    for reference in references:
        latest = db.scalar(select(HumanEvaluation.id).where(
            HumanEvaluation.experiment_submission_id == entry.id,
            HumanEvaluation.evaluator_id == reference.evaluator_id,
            HumanEvaluation.status == "SUBMITTED",
        ).order_by(HumanEvaluation.version.desc()).limit(1))
        if latest != reference.id:
            raise GradingError(409, "Adjudication must reference each evaluator's latest submitted version")


def record_human_evaluation(db: Session, assignment_id: UUID, experiment_id: UUID,
                            submission_id: UUID, data: HumanEvaluationCreate, *, actor: User) -> HumanEvaluation:
    try:
        # Entry locking serializes version allocation, including concurrent requests.
        actor, experiment, entry = _context(db, assignment_id, experiment_id, submission_id, actor, lock=True)
        trusted = {UUID(item["criterion_id"]): item for item in experiment.rubric_snapshot}
        ids = [item.criterion_id for item in data.criteria]
        if not trusted or len(ids) != len(set(ids)) or set(ids) != set(trusted):
            raise GradingError(422, "Human evaluation must account for each supplied criterion exactly once")
        for item in data.criteria:
            maximum = Decimal(trusted[item.criterion_id]["max_marks"])
            if not maximum.is_finite() or maximum <= 0 or item.awarded_marks > maximum:
                raise GradingError(422, "Human awarded marks exceed the trusted rubric maximum")
        previous = db.scalar(select(HumanEvaluation).where(
            HumanEvaluation.experiment_submission_id == entry.id,
            HumanEvaluation.evaluator_id == actor.id,
        ).order_by(HumanEvaluation.version.desc()).limit(1))
        if previous is None and data.supersedes_id is not None:
            raise GradingError(409, "No prior annotation exists for this evaluator")
        if previous is not None and data.supersedes_id != previous.id:
            raise GradingError(409, "A correction must explicitly supersede the evaluator's latest annotation")
        if previous is not None and previous.status == "ADJUDICATED" and data.status != "ADJUDICATED":
            raise GradingError(409, "An adjudication correction must remain adjudicated")
        _validate_adjudication(db, actor, entry, experiment, data)
        evaluation = HumanEvaluation(
            assignment_id=assignment_id, submission_id=submission_id, experiment_id=experiment_id,
            experiment_submission_id=entry.id, evaluator_id=actor.id,
            version=1 if previous is None else previous.version + 1,
            status=data.status, source_sha256=entry.source_sha256, rubric_sha256=experiment.rubric_sha256,
            rubric_snapshot=experiment.rubric_snapshot, rationale=data.rationale,
            supersedes_id=data.supersedes_id, adjudicates_ids=[str(identity) for identity in data.adjudicates_ids],
        )
        evaluation.results = [HumanCriterionResult(
            criterion_id_snapshot=item.criterion_id, name=trusted[item.criterion_id]["name"],
            description=trusted[item.criterion_id]["description"],
            max_marks=Decimal(trusted[item.criterion_id]["max_marks"]),
            awarded_marks=item.awarded_marks, rationale=item.rationale,
        ) for item in data.criteria]
        db.add(evaluation)
        db.commit()
        db.refresh(evaluation)
        list(evaluation.results)
        return evaluation
    except GradingError:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise GradingError(409, "Human annotation conflicted with another write; reload the latest version") from None
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Human annotation persistence is unavailable") from None


def list_human_evaluations(db: Session, assignment_id: UUID, experiment_id: UUID,
                           submission_id: UUID, *, actor: User) -> list[HumanEvaluation]:
    try:
        _, _, entry = _context(db, assignment_id, experiment_id, submission_id, actor)
        return list(db.scalars(select(HumanEvaluation).where(
            HumanEvaluation.experiment_submission_id == entry.id,
        ).options(selectinload(HumanEvaluation.results)).order_by(HumanEvaluation.created_at, HumanEvaluation.id)))
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Human annotation persistence is unavailable") from None
