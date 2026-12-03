"""Independent PostgreSQL queue consumer; never imports a code executor.

Claims and writes use short transactions. A unique claim token fences a worker
whose lease was recovered, and complete validated results commit atomically.
"""

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import logging
import re
import signal
import threading
import time
from uuid import UUID, uuid4

from sqlalchemy import select, tuple_
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.enums import AssignmentStatus
from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings, validate_configuration
from app.llm_grading.errors import ProviderError, ValidationFailure
from app.llm_grading.prompt import PROMPT_VERSION, build_prompt
from app.llm_grading.provider import create_provider
from app.llm_grading.validation import Evaluation, validate_response
from app.reliability.config import settings_for_snapshot
from app.models import Assignment, Submission
from app.models.llm_grading import LLMCriterionResult, LLMGradingRun
from app.services.grading_configuration import lock_assignment_configuration


logger = logging.getLogger("grading.llm")
_PROVIDER_CATEGORIES = {
    "PROVIDER_AUTHENTICATION", "PROVIDER_TIMEOUT", "PROVIDER_RATE_LIMIT",
    "PROVIDER_UNAVAILABLE", "PROVIDER_RESPONSE", "RESPONSE_TOO_LARGE",
    "PROVIDER_CONFIGURATION", "PROVIDER_ERROR",
    "PROVIDER_REQUEST", "PROVIDER_REFUSAL", "INCOMPLETE_RESPONSE",
}


class JobFailure(Exception):
    def __init__(self, category: str, message: str):
        self.category, self.safe_message = category, message
        super().__init__(message)


@dataclass(frozen=True)
class Job:
    id: UUID
    assignment_id: UUID
    submission_id: UUID
    source: str
    source_sha256: str
    assignment: dict
    rubric: list[dict]
    settings: LLMGradingSettings


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def _safe_request_id(value: object) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value) else None


def _safe_usage(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    safe = {key: item for key, item in value.items() if key in {
        "prompt_tokens", "completion_tokens", "input_tokens", "output_tokens", "total_tokens",
    } and type(item) is int and 0 <= item <= 1_000_000_000}
    # A provider may report a cost. Never invent a price for an unknown model.
    cost = value.get("cost_estimate")
    if type(cost) in {float, int, Decimal}:
        amount = Decimal(str(cost))
        if amount.is_finite() and 0 <= amount <= 1_000_000:
            safe["cost_estimate"] = str(amount)
    return safe or None


class LLMGradingWorker:
    def __init__(self, settings: LLMGradingSettings | None = None, *,
                 session_factory=SessionLocal, provider=None):
        self.settings = settings or LLMGradingSettings()
        validate_configuration(self.settings)
        self.session_factory = session_factory
        self.provider = provider if provider is not None else create_provider(self.settings)
        self._provider_override = provider
        self._claims: dict[UUID, UUID] = {}

    def _lock_owned(self, db, run_id: UUID, *, expected_assignment_id: UUID | None = None):
        token = self._claims.get(run_id)
        if token is None:
            return None
        assignment_id = db.scalar(select(LLMGradingRun.assignment_id).where(
            LLMGradingRun.id == run_id,
            LLMGradingRun.status == "RUNNING",
            LLMGradingRun.claim_token == token,
        ))
        if assignment_id is None:
            return None
        if expected_assignment_id is not None and assignment_id != expected_assignment_id:
            raise JobFailure("CONFIGURATION", "The grading run assignment changed during processing.")
        lock_assignment_configuration(db, assignment_id)
        run = self._owned(db, run_id, lock=True)
        if run is None or run.assignment_id != assignment_id:
            db.rollback()
            return None
        return run

    def claim_next(self) -> UUID | None:
        """Commit ownership before provider work, using assignment-first locks."""
        try:
            with self.session_factory() as db:
                candidate = db.execute(select(
                    LLMGradingRun.id, LLMGradingRun.assignment_id,
                ).where(
                    LLMGradingRun.status == "QUEUED",
                ).order_by(LLMGradingRun.queued_at, LLMGradingRun.id).limit(1)
                ).first()
                if candidate is None:
                    db.rollback()
                    return None
                lock_assignment_configuration(db, candidate.assignment_id)
                run = db.scalar(select(LLMGradingRun).where(
                    LLMGradingRun.id == candidate.id,
                    LLMGradingRun.assignment_id == candidate.assignment_id,
                    LLMGradingRun.status == "QUEUED",
                ).with_for_update(skip_locked=True).execution_options(populate_existing=True))
                if run is None:
                    db.rollback()
                    return None
                token = uuid4()
                run.status = "RUNNING"
                run.claim_token = token
                run.started_at = datetime.now(timezone.utc)
                db.commit()
                self._claims[run.id] = token
                return run.id
        except SQLAlchemyError:
            raise GradingError(503, "LLM grading queue is unavailable; retry later") from None

    def _owned(self, db, run_id: UUID, *, lock: bool = False):
        token = self._claims.get(run_id)
        if token is None:
            return None
        query = select(LLMGradingRun).where(
            LLMGradingRun.id == run_id, LLMGradingRun.status == "RUNNING",
            LLMGradingRun.claim_token == token,
        ).execution_options(populate_existing=True)
        if lock:
            query = query.with_for_update()
        return db.scalar(query)

    def _snapshot(self, run_id: UUID) -> Job:
        with self.session_factory() as db:
            run = self._owned(db, run_id)
            if run is None:
                raise JobFailure("OWNERSHIP_LOST", "The worker no longer owns this grading run.")
            submission = db.get(Submission, run.submission_id)
            assignment = db.get(Assignment, run.assignment_id)
            try:
                effective = (settings_for_snapshot(run.generation_config, self.settings)
                             if run.generation_config is not None else self.settings)
            except GradingError:
                raise JobFailure("CONFIGURATION", "The frozen generation configuration is unavailable.") from None
            self._check_experiment(db, run)
            if (submission is None or assignment is None
                    or submission.assignment_id != run.assignment_id
                    or assignment.status not in {AssignmentStatus.PUBLISHED, AssignmentStatus.CLOSED}
                    or submission.language.value != run.language
                    or assignment.language != submission.language
                    or run.prompt_version != PROMPT_VERSION
                    or run.provider != effective.provider or run.model != effective.model
                    or not isinstance(run.rubric_snapshot, list) or not run.rubric_snapshot
                    or len(run.rubric_snapshot) > effective.max_criteria
                    or _digest(run.rubric_snapshot) != run.rubric_sha256):
                raise JobFailure("CONFIGURATION", "Grading inputs or worker configuration changed; request a new run.")
            source = submission.source_code.encode("utf-8")
            if hashlib.sha256(source).hexdigest() != run.source_sha256:
                raise JobFailure("SOURCE_CHANGED", "Submission source changed after enqueue; request a new run.")
            if not source or len(source) > effective.max_source_bytes:
                raise JobFailure("CONFIGURATION", "Submission exceeds the worker source limits.")
            snapshot_bytes = len(json.dumps(run.rubric_snapshot, sort_keys=True,
                separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
            snapshot_bytes += len(json.dumps(run.assignment_snapshot, sort_keys=True,
                ensure_ascii=False).encode("utf-8"))
            if snapshot_bytes > effective.max_snapshot_bytes:
                raise JobFailure("CONFIGURATION", "Grading snapshots exceed the worker limits.")
            # The session closes here, before invoking the external provider.
            return Job(run.id, run.assignment_id, run.submission_id, submission.source_code, run.source_sha256,
                       run.assignment_snapshot, run.rubric_snapshot, effective)

    @staticmethod
    def _check_experiment(db, run) -> None:
        if run.experiment_id is None:
            return
        from app.reliability.control import check_experiment_run
        from app.reliability.errors import ExperimentInputError
        try:
            check_experiment_run(db, run)
        except ExperimentInputError as error:
            raise JobFailure(error.category, error.safe_message) from None

    def _record_attempt(self, run_id: UUID) -> None:
        with self.session_factory() as db:
            run = self._lock_owned(db, run_id)
            if run is None:
                raise JobFailure("OWNERSHIP_LOST", "The worker no longer owns this grading run.")
            run.attempt_count += 1
            db.commit()

    def _record_response(self, run_id: UUID, duration_ms: int, response=None) -> None:
        with self.session_factory() as db:
            run = self._lock_owned(db, run_id)
            if run is None:
                raise JobFailure("OWNERSHIP_LOST", "The worker no longer owns this grading run.")
            run.request_duration_ms = (run.request_duration_ms or 0) + duration_ms
            if response is not None:
                run.provider_request_id = _safe_request_id(response.request_id)
                usage = _safe_usage(response.usage)
                if usage:
                    # Aggregate usage across discarded validation attempts too.
                    aggregate = dict(run.token_usage or {})
                    for key, value in usage.items():
                        aggregate[key] = (str(Decimal(aggregate.get(key, "0")) + Decimal(value))
                                          if key == "cost_estimate" else aggregate.get(key, 0) + value)
                    input_tokens = usage.get("prompt_tokens", usage.get("input_tokens"))
                    output_tokens = usage.get("completion_tokens", usage.get("output_tokens"))
                    if type(input_tokens) is int and type(output_tokens) is int:
                        aggregate["_usage_reported_attempts"] = aggregate.get("_usage_reported_attempts", 0) + 1
                    run.token_usage = aggregate
            db.commit()

    def _evaluate(self, job: Job, cancellation: threading.Event) -> Evaluation:
        messages = build_prompt(job.assignment, job.rubric, job.source)
        settings = job.settings
        provider = (self._provider_override if self._provider_override is not None else
                    self.provider if settings == self.settings else create_provider(settings))
        for validation_attempt in range(settings.validation_attempts):
            response = None
            for attempt in range(settings.max_attempts):
                if cancellation.is_set():
                    raise JobFailure("WORKER_INTERRUPTED", "Grading was interrupted; no score was assigned.")
                self._record_attempt(job.id)
                start = time.monotonic()
                try:
                    response = provider.generate(messages, schema=Evaluation.model_json_schema())
                except ProviderError as error:
                    self._record_response(job.id, max(0, int((time.monotonic() - start) * 1000)))
                    if not error.retryable or attempt + 1 == settings.max_attempts:
                        category = error.category if error.category in _PROVIDER_CATEGORIES else "PROVIDER_ERROR"
                        raise JobFailure(category, "The LLM provider could not complete grading; no score was assigned.") from None
                    delay = min(settings.retry_base_seconds * 2 ** attempt, 30)
                    if cancellation.wait(delay):
                        raise JobFailure("WORKER_INTERRUPTED", "Grading was interrupted; no score was assigned.")
                    continue
                self._record_response(job.id, max(0, int((time.monotonic() - start) * 1000)), response)
                break
            if cancellation.is_set():
                raise JobFailure("WORKER_INTERRUPTED", "Grading was interrupted; no score was assigned.")
            try:
                return validate_response(response.content, job.rubric, job.source,
                                         max_response_bytes=settings.max_response_bytes)
            except ValidationFailure:
                if validation_attempt + 1 == settings.validation_attempts:
                    raise JobFailure("INVALID_RESPONSE", "The provider returned invalid grading evidence; no score was assigned.") from None
                # Retry the original prompt only. Never reflect untrusted raw
                # responses or validation exceptions into trusted instructions.
        raise JobFailure("INVALID_RESPONSE", "No valid grading response was available.")

    def _event(self, run, event: str) -> None:
        logger.info(json.dumps({
            "event": event, "run_id": str(run.id), "submission_id": str(run.submission_id),
            "status": run.status, "provider": run.provider, "model": run.model,
            "prompt_version": run.prompt_version, "rubric_sha256": run.rubric_sha256,
            "request_duration_ms": run.request_duration_ms, "attempt_count": run.attempt_count,
            "validated_criterion_count": run.validated_criterion_count,
            "error_category": run.error_category, "token_usage": run.token_usage,
        }, separators=(",", ":")))

    def _complete(self, job: Job, evaluation: Evaluation, cancellation: threading.Event) -> None:
        with self.session_factory() as db:
            run = self._lock_owned(db, job.id, expected_assignment_id=job.assignment_id)
            if run is None:
                return
            assignment = db.get(Assignment, run.assignment_id, populate_existing=True)
            if assignment is None or run.configuration_version > assignment.grading_config_version:
                raise JobFailure("CONFIGURATION", "Grading configuration is incompatible; request a new run.")
            if cancellation.is_set():
                raise JobFailure("WORKER_INTERRUPTED", "Grading was interrupted; no score was assigned.")
            self._check_experiment(db, run)
            submission = db.scalar(select(Submission).where(Submission.id == job.submission_id)
                                   .with_for_update().execution_options(populate_existing=True))
            if submission is None or hashlib.sha256(submission.source_code.encode("utf-8")).hexdigest() != job.source_sha256:
                raise JobFailure("SOURCE_CHANGED", "Submission source changed during grading; request a new run.")
            by_id = {str(item.criterion_id): item for item in evaluation.criteria}
            raw = Decimal("0")
            maximum = Decimal("0")
            for position, criterion in enumerate(job.rubric, start=1):
                result = by_id[criterion["criterion_id"]]
                raw += result.awarded_marks
                maximum += Decimal(criterion["max_marks"])
                db.add(LLMCriterionResult(
                    run_id=run.id, criterion_id_snapshot=UUID(criterion["criterion_id"]), position=position,
                    name=criterion["name"], description=criterion["description"],
                    max_marks=Decimal(criterion["max_marks"]), awarded_marks=result.awarded_marks,
                    explanation=result.explanation,
                    evidence=[item.model_dump(mode="json") for item in result.evidence],
                    suggestions=result.suggestions, evidence_sufficient=result.evidence_sufficient,
                ))
            if maximum <= 0:
                raise JobFailure("CONFIGURATION", "No positive LLM rubric maximum is available.")
            run.status = "COMPLETED"
            run.validated_criterion_count = len(evaluation.criteria)
            run.llm_raw_score, run.llm_maximum_score = raw, maximum
            run.llm_percentage = (raw / maximum * 100).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            run.completed_at = datetime.now(timezone.utc)
            run.claim_token = None
            db.commit()
            self._event(run, "llm_run_finished")

    def _fail(self, run_id: UUID, category: str, message: str) -> None:
        try:
            with self.session_factory() as db:
                run = self._lock_owned(db, run_id)
                if run is None:
                    return
                run.status = "FAILED"
                run.error_category, run.error_message = category, message
                run.completed_at = datetime.now(timezone.utc)
                run.claim_token = None
                # No criterion records or score fields are published on failure.
                db.commit()
                self._event(run, "llm_run_finished")
        except SQLAlchemyError:
            raise GradingError(503, "LLM grading persistence failed; the running job requires stale recovery") from None

    def process_run(self, run_id: UUID, *, cancel_event: threading.Event | None = None) -> None:
        """Process only this worker's claim, never adopt someone else's run."""
        if run_id not in self._claims:
            return
        cancellation = cancel_event if cancel_event is not None else threading.Event()
        try:
            if cancellation.is_set():
                raise JobFailure("WORKER_INTERRUPTED", "Grading was interrupted; no score was assigned.")
            job = self._snapshot(run_id)
            evaluation = self._evaluate(job, cancellation)
            self._complete(job, evaluation, cancellation)
        except JobFailure as error:
            self._fail(run_id, error.category, error.safe_message)
        except (KeyboardInterrupt, SystemExit):
            self._fail(run_id, "WORKER_INTERRUPTED", "Grading was interrupted; no score was assigned.")
        except SQLAlchemyError:
            self._fail(run_id, "PERSISTENCE", "Grading persistence failed; no score was assigned.")
        except Exception:
            # Provider exception text and response bodies are never loggable.
            self._fail(run_id, "INTERNAL_ERROR", "LLM grading could not complete; no score was assigned.")
        finally:
            self._claims.pop(run_id, None)

    def recover_stale_runs(self) -> int:
        now = datetime.now(timezone.utc)
        cursor = None
        recovered = 0
        try:
            while True:
                with self.session_factory() as db:
                    query = select(
                        LLMGradingRun.id,
                        LLMGradingRun.assignment_id,
                        LLMGradingRun.started_at,
                    ).where(
                        LLMGradingRun.status == "RUNNING",
                        LLMGradingRun.started_at.is_not(None),
                        LLMGradingRun.started_at <= now,
                    )
                    if cursor is not None:
                        started_cursor, id_cursor = cursor
                        query = query.where(tuple_(
                            LLMGradingRun.started_at, LLMGradingRun.id,
                        ) > tuple_(started_cursor, id_cursor))
                    candidates = list(db.execute(query.order_by(
                        LLMGradingRun.started_at, LLMGradingRun.id,
                    ).limit(100)))
                    db.rollback()
                if not candidates:
                    return recovered
                cursor = (candidates[-1].started_at, candidates[-1].id)
                for run_id, assignment_id, _started_at in candidates:
                    with self.session_factory() as db:
                        lock_assignment_configuration(db, assignment_id)
                        run = db.scalar(select(LLMGradingRun).where(
                            LLMGradingRun.id == run_id,
                            LLMGradingRun.assignment_id == assignment_id,
                            LLMGradingRun.status == "RUNNING",
                            LLMGradingRun.started_at.is_not(None),
                        ).with_for_update(skip_locked=True)
                            .execution_options(populate_existing=True))
                        if run is None:
                            db.rollback()
                            continue
                        lease = self.settings.stale_after_seconds
                        if isinstance(run.generation_config, dict):
                            stored_lease = run.generation_config.get("stale_after_seconds")
                            if type(stored_lease) is int and 60 <= stored_lease <= 86400:
                                lease = stored_lease
                        started = run.started_at
                        if started.tzinfo is None:
                            started = started.replace(tzinfo=timezone.utc)
                        if started >= now - timedelta(seconds=lease):
                            db.rollback()
                            continue
                        run.status, run.claim_token = "FAILED", None
                        run.error_category = "WORKER_INTERRUPTED"
                        run.error_message = "The worker lease expired; request a new run. No score was assigned."
                        run.completed_at = now
                        db.commit()
                        self._event(run, "llm_run_recovered")
                        recovered += 1
                if len(candidates) < 100:
                    return recovered
        except SQLAlchemyError:
            raise GradingError(503, "LLM grading recovery persistence is unavailable") from None

    def run_once(self, *, cancel_event: threading.Event | None = None) -> bool:
        self.recover_stale_runs()
        self._advance_experiments()
        if cancel_event is not None and cancel_event.is_set():
            return False
        run_id = self.claim_next()
        if run_id is None:
            return False
        self.process_run(run_id, cancel_event=cancel_event)
        self._advance_experiments()
        return True

    def _advance_experiments(self) -> None:
        from app.reliability.control import advance_experiments
        with self.session_factory() as db:
            advance_experiments(db)


def main() -> int:
    parser = argparse.ArgumentParser(description="Consume the independent LLM grading queue")
    parser.add_argument("--once", action="store_true", help="Process at most one queued run")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda _signum, _frame: stop.set())
    try:
        worker = LLMGradingWorker()
    except Exception:
        logger.error("LLM worker configuration is unavailable; check provider and database settings.")
        return 1
    while not stop.is_set():
        try:
            worker.run_once(cancel_event=stop)
        except GradingError:
            logger.error("LLM queue persistence is unavailable; a running job may require stale recovery.")
            if args.once:
                return 1
        if args.once:
            break
        stop.wait(worker.settings.worker_poll_seconds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
