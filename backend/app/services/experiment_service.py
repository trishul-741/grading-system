"""Assignment-scoped experiment configuration and explicit execution control."""

from datetime import datetime, timezone
import hashlib
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.auth.authorization import require_assignment_staff
from app.grading.enums import RunStatus
from app.grading.errors import GradingError
from app.llm_grading.config import get_llm_grading_settings, validate_configuration
from app.llm_grading.prompt import PROMPT_VERSION
from app.models import Rubric, Submission
from app.models.llm_grading import LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun
from app.models.reliability import ExperimentAttempt, ExperimentSubmission, GradingExperiment
from app.reliability.config import generation_snapshot
from app.schemas.experiment import ExperimentCreate
from app.services.llm_grading_service import build_grading_snapshot


def _staff(db, assignment_id, actor):
    try:
        return require_assignment_staff(db, assignment_id, actor)
    except HTTPException as exc:
        raise GradingError(exc.status_code, str(exc.detail)) from None


def rubric_configuration_digest(db, assignment_id) -> str:
    """Include TEST definitions too, without sending their data to the model."""
    rows = db.scalars(select(Rubric).where(Rubric.assignment_id == assignment_id)
                      .order_by(Rubric.id).execution_options(populate_existing=True))
    data = [{"id": str(row.id), "name": row.criterion, "description": row.description,
             "max_marks": format(row.max_marks, ".2f"), "weight": format(row.weight, ".2f"),
             "evaluation_type": row.evaluation_type.value} for row in rows]
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def _load(db, assignment_id, experiment_id, *, lock=False):
    query = select(GradingExperiment).where(
        GradingExperiment.id == experiment_id, GradingExperiment.assignment_id == assignment_id,
    ).options(selectinload(GradingExperiment.entries).selectinload(ExperimentSubmission.attempts)
              .selectinload(ExperimentAttempt.run).options(
                  selectinload(LLMGradingRun.results), selectinload(LLMGradingRun.attempts)))
    if lock:
        query = query.with_for_update()
    experiment = db.scalar(query.execution_options(populate_existing=True))
    if experiment is None:
        raise GradingError(404, "Experiment not found")
    return experiment


def get_experiment(db, assignment_id: UUID, experiment_id: UUID, *, actor):
    try:
        _staff(db, assignment_id, actor)
        return _load(db, assignment_id, experiment_id)
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Experiment persistence is unavailable") from None


def create_experiment(db, assignment_id: UUID, data: ExperimentCreate, *, actor, settings=None):
    try:
        assignment = _staff(db, assignment_id, actor)
        settings = settings or get_llm_grading_settings()
        values = settings.model_dump()
        values.update(data.generation_settings.model_dump(exclude_unset=True))
        settings = type(settings).model_validate(values)
        validate_configuration(settings)
        if len(data.submission_ids) * data.repetitions > 1000:
            raise GradingError(422, "Experiment exceeds the 1000 planned-run limit")
        submissions = list(db.scalars(select(Submission).where(
            Submission.assignment_id == assignment_id, Submission.id.in_(data.submission_ids),
        ).order_by(Submission.id).with_for_update().execution_options(populate_existing=True)))
        if len(submissions) != len(data.submission_ids):
            raise GradingError(404, "One or more selected submissions were not found in this assignment")
        by_id = {row.id: row for row in submissions}
        snapshots = [build_grading_snapshot(db, assignment, by_id[identity], settings)
                     for identity in data.submission_ids]
        if sum(len(item["source"].encode("utf-8")) for item in snapshots) > 8 * 1024 * 1024:
            raise GradingError(422, "Experiment source snapshots exceed the dataset byte limit")
        first = snapshots[0]
        if len(submissions) * data.repetitions * len(first["rubric_snapshot"]) > 100000:
            raise GradingError(422, "Experiment exceeds the planned criterion-observation limit")
        if any(item["rubric_sha256"] != first["rubric_sha256"]
               or item["assignment_snapshot"] != first["assignment_snapshot"] for item in snapshots):
            raise GradingError(409, "Assignment or rubric changed while configuring the experiment")
        analysis_config = data.analysis_config.model_dump(mode="json")
        analysis_config["rubric_configuration_sha256"] = rubric_configuration_digest(db, assignment_id)
        experiment = GradingExperiment(
            assignment_id=assignment_id, name=data.name, description=data.description,
            hypothesis=data.hypothesis, created_by=actor.id,
            provider=settings.provider, model=settings.model, prompt_version=PROMPT_VERSION,
            generation_config=generation_snapshot(settings), repetitions=data.repetitions,
            status="DRAFT", rubric_snapshot=first["rubric_snapshot"],
            rubric_sha256=first["rubric_sha256"], assignment_snapshot=first["assignment_snapshot"],
            pricing=data.pricing.model_dump(mode="json") if data.pricing else None,
            analysis_config=analysis_config,
        )
        experiment.entries = []
        for position, (submission_id, snapshot) in enumerate(zip(data.submission_ids, snapshots), 1):
            objective_id = db.scalar(select(ObjectiveGradingRun.id).where(
                ObjectiveGradingRun.assignment_id == assignment_id,
                ObjectiveGradingRun.submission_id == submission_id,
                ObjectiveGradingRun.source_sha256 == snapshot["source_sha256"],
                ObjectiveGradingRun.status == RunStatus.COMPLETED,
            ).order_by(ObjectiveGradingRun.queued_at.desc(), ObjectiveGradingRun.id.desc()).limit(1))
            entry = ExperimentSubmission(
                submission_id=submission_id, position=position,
                source_sha256=snapshot["source_sha256"], source_snapshot=snapshot["source"],
                objective_run_id_snapshot=objective_id,
            )
            entry.attempts = [ExperimentAttempt(repetition_index=index, status="PENDING")
                              for index in range(1, data.repetitions + 1)]
            experiment.entries.append(entry)
        db.add(experiment)
        db.commit()
        return _load(db, assignment_id, experiment.id)
    except GradingError:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise GradingError(409, "Experiment configuration conflicted with another operation") from None
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Experiment persistence is unavailable") from None


def start_experiment(db, assignment_id: UUID, experiment_id: UUID, *, actor):
    try:
        _staff(db, assignment_id, actor)
        experiment = _load(db, assignment_id, experiment_id, lock=True)
        if experiment.status != "DRAFT":
            raise GradingError(409, "An experiment can be started only once from DRAFT")
        experiment.status = "RUNNING"
        experiment.started_at = datetime.now(timezone.utc)
        db.commit()
        from app.reliability.control import advance_experiments
        advance_experiments(db, experiment_id=experiment_id)
        return _load(db, assignment_id, experiment_id)
    except GradingError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Experiment execution persistence is unavailable") from None


def cancel_experiment(db, assignment_id: UUID, experiment_id: UUID, *, actor):
    try:
        _staff(db, assignment_id, actor)
        experiment = _load(db, assignment_id, experiment_id, lock=True)
        if experiment.status not in {"DRAFT", "RUNNING"}:
            raise GradingError(409, "Only draft or running experiments can be cancelled")
        now = datetime.now(timezone.utc)
        for entry in experiment.entries:
            for attempt in entry.attempts:
                if attempt.run_id is not None:
                    run = db.scalar(select(LLMGradingRun).where(LLMGradingRun.id == attempt.run_id)
                                    .with_for_update().execution_options(populate_existing=True))
                    if run is not None and run.status in {"QUEUED", "RUNNING"}:
                        run.status, run.claim_token = "FAILED", None
                        run.completed_at = now
                        run.error_category = "EXPERIMENT_CANCELLED"
                        run.error_message = "The experiment was cancelled; no score was assigned."
                        attempt.status, attempt.error_category = "CANCELLED", "EXPERIMENT_CANCELLED"
                    elif run is not None:
                        attempt.status = run.status
                        attempt.error_category = run.error_category
                elif attempt.status == "PENDING":
                    attempt.status, attempt.error_category = "CANCELLED", "EXPERIMENT_CANCELLED"
        experiment.status, experiment.completed_at = "CANCELLED", now
        db.commit()
        return _load(db, assignment_id, experiment_id)
    except GradingError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Experiment cancellation persistence is unavailable") from None
