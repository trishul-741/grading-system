"""PostgreSQL-backed repetition scheduling around the existing LLM worker.

This module performs no provider request and owns its short transactions. Each
submission has at most one active run, including across independent experiments.
"""

from datetime import datetime, timedelta, timezone
import hashlib

from sqlalchemy import select, tuple_
from sqlalchemy.exc import SQLAlchemyError

from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings
from app.llm_grading.prompt import detect_adversarial_indicators, SUPPORTED_PROMPT_VERSIONS
from app.models import Assignment, Submission
from app.models.llm_grading import LLMGradingRun
from app.models.reliability import ExperimentAttempt, ExperimentSubmission, GradingExperiment
from app.reliability.errors import ExperimentInputError
from app.services.llm_grading_service import build_grading_snapshot


def input_change_category(db, experiment, entry) -> str | None:
    """Identify live changes without combining incompatible historical results."""
    from app.services.experiment_service import rubric_configuration_digest

    submission = db.get(Submission, entry.submission_id, populate_existing=True)
    assignment = db.get(Assignment, experiment.assignment_id, populate_existing=True)
    if submission is None or assignment is None:
        return "INPUT_INVALID"
    try:
        if hashlib.sha256(entry.source_snapshot.encode("utf-8")).hexdigest() != entry.source_sha256:
            return "INPUT_INVALID"
        if (submission.assignment_id != experiment.assignment_id
                or hashlib.sha256(submission.source_code.encode("utf-8")).hexdigest() != entry.source_sha256):
            return "SOURCE_CHANGED"
        if rubric_configuration_digest(db, experiment.assignment_id) != experiment.analysis_config.get("rubric_configuration_sha256"):
            return "RUBRIC_CHANGED"
        values = {key: value for key, value in experiment.generation_config.items()
                  if key in LLMGradingSettings.model_fields and key != "api_key"}
        snapshot = build_grading_snapshot(db, assignment, submission, LLMGradingSettings.model_validate(values))
        if snapshot["rubric_sha256"] != experiment.rubric_sha256:
            return "RUBRIC_CHANGED"
        if snapshot["assignment_snapshot"] != experiment.assignment_snapshot:
            return "ASSIGNMENT_CHANGED"
    except (GradingError, ValueError, TypeError, UnicodeError, AttributeError):
        return "INPUT_INVALID"
    return None


def check_experiment_run(db, run) -> None:
    if run.experiment_id is None:
        return
    experiment = db.get(GradingExperiment, run.experiment_id, populate_existing=True)
    if experiment is None or experiment.status != "RUNNING":
        raise ExperimentInputError("EXPERIMENT_CANCELLED", "The experiment is no longer active; no score was assigned.")
    attempt = db.scalar(select(ExperimentAttempt).where(ExperimentAttempt.run_id == run.id)
                        .execution_options(populate_existing=True))
    if attempt is None:
        raise ExperimentInputError("EXPERIMENT_CONFIGURATION", "The run is not linked to its experiment attempt.")
    entry = db.get(ExperimentSubmission, attempt.experiment_submission_id)
    if (entry is None or entry.experiment_id != experiment.id
            or run.submission_id != entry.submission_id or run.assignment_id != experiment.assignment_id
            or run.source_sha256 != entry.source_sha256 or run.rubric_snapshot != experiment.rubric_snapshot
            or run.rubric_sha256 != experiment.rubric_sha256 or run.assignment_snapshot != experiment.assignment_snapshot
            or run.generation_config != experiment.generation_config or run.provider != experiment.provider
            or run.model != experiment.model or run.prompt_version != experiment.prompt_version
            or experiment.prompt_version not in SUPPORTED_PROMPT_VERSIONS):
        raise ExperimentInputError("EXPERIMENT_CONFIGURATION", "The grading run does not match its controlled experiment.")
    category = input_change_category(db, experiment, entry)
    if category:
        raise ExperimentInputError(category, "Experiment source, rubric, or assignment context changed; no score was assigned.")


def _advance_locked(db, experiment) -> int:
    created = 0
    entries = list(db.scalars(select(ExperimentSubmission).where(
        ExperimentSubmission.experiment_id == experiment.id,
    ).order_by(ExperimentSubmission.position)))
    for entry in entries:
        attempts = list(db.scalars(select(ExperimentAttempt).where(
            ExperimentAttempt.experiment_submission_id == entry.id,
        ).order_by(ExperimentAttempt.repetition_index).execution_options(populate_existing=True)))
        for attempt in attempts:
            if attempt.status == "ENQUEUED":
                run = db.get(LLMGradingRun, attempt.run_id, populate_existing=True)
                if run is not None and run.status in {"COMPLETED", "FAILED"}:
                    attempt.status, attempt.error_category = run.status, run.error_category
        pending = next((attempt for attempt in attempts if attempt.status == "PENDING"), None)
        if pending is None or any(attempt.status == "ENQUEUED" for attempt in attempts):
            continue
        # The same lock order as the regular enqueue service protects the global
        # partial unique active-run index, including across experiments.
        submission = db.scalar(select(Submission).where(Submission.id == entry.submission_id)
                               .with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if submission is None:
            continue
        if db.scalar(select(LLMGradingRun.id).where(
            LLMGradingRun.submission_id == entry.submission_id,
            LLMGradingRun.status.in_(["QUEUED", "RUNNING"]),
        )) is not None:
            continue
        changed = input_change_category(db, experiment, entry)
        now = datetime.now(timezone.utc)
        run = LLMGradingRun(
            assignment_id=experiment.assignment_id, submission_id=entry.submission_id,
            experiment_id=experiment.id, generation_config=experiment.generation_config,
            status="FAILED" if changed else "QUEUED", provider=experiment.provider, model=experiment.model,
            prompt_version=experiment.prompt_version, rubric_snapshot=experiment.rubric_snapshot,
            rubric_sha256=experiment.rubric_sha256, assignment_snapshot=experiment.assignment_snapshot,
            source_sha256=entry.source_sha256, language=experiment.assignment_snapshot["language"],
            queued_at=now, completed_at=now if changed else None,
            retry_deadline_at=(now if changed else now + timedelta(
                seconds=experiment.generation_config.get("retry_max_elapsed_seconds", 172800))),
            error_category=changed,
            error_message="Experiment inputs changed; no score was assigned." if changed else None,
            adversarial_indicators=detect_adversarial_indicators(entry.source_snapshot),
            validated_criterion_count=0, attempt_count=0,
        )
        run.results = []
        db.add(run)
        db.flush()
        pending.run_id = run.id
        pending.status, pending.error_category = ("FAILED", changed) if changed else ("ENQUEUED", None)
        created += 1
    db.flush()
    remaining = db.scalar(select(ExperimentAttempt.id).join(ExperimentSubmission).where(
        ExperimentSubmission.experiment_id == experiment.id,
        ExperimentAttempt.status.in_(["PENDING", "ENQUEUED"]),
    ).limit(1))
    if remaining is None:
        has_failure = db.scalar(select(ExperimentAttempt.id).join(ExperimentSubmission).where(
            ExperimentSubmission.experiment_id == experiment.id, ExperimentAttempt.status != "COMPLETED",
        ).limit(1)) is not None
        experiment.status = "COMPLETED_WITH_FAILURES" if has_failure else "COMPLETED"
        experiment.completed_at = datetime.now(timezone.utc)
    return created


def advance_experiments(db, *, experiment_id=None) -> int:
    """Scan keyset pages, with one short transaction per experiment.

    Waiting experiments remain RUNNING. A fixed first-page limit would keep
    visiting those same rows and starve runnable experiments on later pages.
    """
    try:
        query = select(GradingExperiment.id, GradingExperiment.created_at).where(GradingExperiment.status == "RUNNING")
        if experiment_id is not None:
            query = query.where(GradingExperiment.id == experiment_id)
        created = 0
        cursor = None
        while True:
            page = query
            if cursor is not None:
                page = page.where(tuple_(GradingExperiment.created_at, GradingExperiment.id) > cursor)
            rows = list(db.execute(page.order_by(GradingExperiment.created_at, GradingExperiment.id).limit(50)))
            db.commit()
            if not rows:
                break
            cursor = (rows[-1].created_at, rows[-1].id)
            for identity, _created_at in rows:
                experiment = db.scalar(select(GradingExperiment).where(
                    GradingExperiment.id == identity, GradingExperiment.status == "RUNNING",
                ).with_for_update(skip_locked=True).execution_options(populate_existing=True))
                if experiment is not None:
                    created += _advance_locked(db, experiment)
                db.commit()
            if len(rows) < 50:
                break
        return created
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Experiment scheduling persistence is unavailable") from None
