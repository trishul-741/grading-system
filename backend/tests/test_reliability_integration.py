"""Opt-in PostgreSQL reliability persistence/concurrency, with mocked models.

Only UUID-owned rows are inserted/deleted. Use a migrated disposable/test database
with an empty LLM queue and no other LLM workers; no paid provider call is made.
"""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from dotenv import dotenv_values
import pytest
from sqlalchemy import create_engine, delete, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.enums import AssignmentStatus, EvaluationType, ProgrammingLanguage, UserRole
from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings
from app.llm_grading.errors import ProviderError
from app.llm_grading.provider import ProviderResponse
from app.models import (
    AdversarialCase, Assignment, AssignmentTAMembership, ExperimentAttempt,
    ExperimentSubmission, GradingExperiment, HumanCriterionResult, HumanEvaluation,
    LLMCriterionResult, LLMGradingRun, Rubric, Submission, User,
)
from app.schemas.experiment import ExperimentCreate
from app.schemas.human_evaluation import HumanEvaluationCreate
from app.services.experiment_service import create_experiment, start_experiment, cancel_experiment
from app.services.human_evaluation_service import record_human_evaluation


pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.getenv("RELIABILITY_INTEGRATION_TESTS") != "1",
    reason="Not run: set RELIABILITY_INTEGRATION_TESTS=1 with migrated PostgreSQL",
)]


def settings():
    return LLMGradingSettings(provider="openai_compatible", model="mock-reliability-model",
                              api_key="test-only-key-never-send", retry_base_seconds=0)


@pytest.fixture(scope="module")
def reliability_postgres_engine():
    backend = Path(__file__).resolve().parents[1]
    database_url = os.getenv("RELIABILITY_TEST_DATABASE_URL") or dotenv_values(backend.parent / ".env").get("DATABASE_URL")
    if not database_url or make_url(database_url).get_backend_name() != "postgresql":
        pytest.fail("Reliability integration requires configured PostgreSQL", pytrace=False)
    engine = create_engine(database_url, pool_pre_ping=True, connect_args={
        "connect_timeout": 5, "options": "-c statement_timeout=15000 -c lock_timeout=10000",
    })
    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            for name in ("grading_experiments", "experiment_attempts", "human_evaluations", "adversarial_cases"):
                assert inspector.has_table(name), "Run Alembic upgrade head first"
            actual = set(connection.execute(text("SELECT version_num FROM alembic_version")).scalars())
            assert actual == set(ScriptDirectory.from_config(Config(str(backend / "alembic.ini"))).get_heads())
    except SQLAlchemyError:
        engine.dispose()
        pytest.fail("Configured PostgreSQL reliability database is unavailable", pytrace=False)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def research_data(reliability_postgres_engine) -> Iterator[SimpleNamespace]:
    data = SimpleNamespace(engine=reliability_postgres_engine,
                           instructor_id=uuid4(), student_id=uuid4(), ta_id=uuid4(),
                           assignment_id=uuid4(), submission_id=uuid4(), criterion_id=uuid4())
    marker = uuid4().hex
    with Session(data.engine) as db:
        assert db.scalar(select(LLMGradingRun.id).where(LLMGradingRun.status.in_(["QUEUED", "RUNNING"])).limit(1)) is None, "Use an empty LLM queue with no competing workers"
        assert db.scalar(select(GradingExperiment.id).where(GradingExperiment.status == "RUNNING").limit(1)) is None, "Use a test database without other active experiments"
    try:
        with Session(data.engine) as db:
            db.add_all([
                User(id=data.instructor_id, name="Research owner", email=f"owner-{marker}@reliability.test", password_hash="test-only", role=UserRole.INSTRUCTOR),
                User(id=data.student_id, name="Research student", email=f"student-{marker}@reliability.test", password_hash="test-only", role=UserRole.STUDENT),
                User(id=data.ta_id, name="Research annotator", email=f"ta-{marker}@reliability.test", password_hash="test-only", role=UserRole.TA),
            ])
            db.flush()
            db.add(Assignment(id=data.assignment_id, created_by=data.instructor_id,
                title="Reliability synthetic integration", description="Implement a small function.",
                language=ProgrammingLanguage.CPP, status=AssignmentStatus.PUBLISHED))
            db.flush()
            db.add_all([
                Rubric(id=data.criterion_id, assignment_id=data.assignment_id, criterion="Readability",
                       description="Use clear code.", max_marks=5, weight=100, evaluation_type=EvaluationType.LLM),
                Submission(id=data.submission_id, assignment_id=data.assignment_id, student_id=data.student_id,
                           submission_number=1, source_code="int main(){return 0;}", language=ProgrammingLanguage.CPP, status="SUBMITTED"),
                AssignmentTAMembership(assignment_id=data.assignment_id, ta_id=data.ta_id, granted_by=data.instructor_id),
            ])
            db.commit()
        yield data
    finally:
        with Session(data.engine) as db:
            experiment_ids = select(GradingExperiment.id).where(GradingExperiment.assignment_id == data.assignment_id)
            annotation_ids = select(HumanEvaluation.id).where(HumanEvaluation.assignment_id == data.assignment_id)
            db.execute(delete(HumanCriterionResult).where(HumanCriterionResult.human_evaluation_id.in_(annotation_ids)))
            # Corrections reference older versions with RESTRICT; delete newest first.
            for identity in db.scalars(select(HumanEvaluation.id).where(HumanEvaluation.assignment_id == data.assignment_id)
                                       .order_by(HumanEvaluation.version.desc(), HumanEvaluation.created_at.desc())).all():
                db.execute(delete(HumanEvaluation).where(HumanEvaluation.id == identity))
            db.execute(delete(AdversarialCase).where(AdversarialCase.assignment_id == data.assignment_id))
            entry_ids = select(ExperimentSubmission.id).where(ExperimentSubmission.experiment_id.in_(experiment_ids))
            db.execute(delete(ExperimentAttempt).where(ExperimentAttempt.experiment_submission_id.in_(entry_ids)))
            run_ids = select(LLMGradingRun.id).where(LLMGradingRun.submission_id == data.submission_id)
            db.execute(delete(LLMCriterionResult).where(LLMCriterionResult.run_id.in_(run_ids)))
            db.execute(delete(LLMGradingRun).where(LLMGradingRun.submission_id == data.submission_id))
            db.execute(delete(ExperimentSubmission).where(ExperimentSubmission.experiment_id.in_(experiment_ids)))
            db.execute(delete(GradingExperiment).where(GradingExperiment.assignment_id == data.assignment_id))
            db.execute(delete(Rubric).where(Rubric.assignment_id == data.assignment_id))
            db.execute(delete(Submission).where(Submission.id == data.submission_id))
            db.execute(delete(AssignmentTAMembership).where(AssignmentTAMembership.assignment_id == data.assignment_id))
            db.execute(delete(Assignment).where(Assignment.id == data.assignment_id))
            db.execute(delete(User).where(User.id.in_([data.instructor_id, data.student_id, data.ta_id])))
            db.commit()


def configure(data, repetitions=3):
    with Session(data.engine) as db:
        return create_experiment(db, data.assignment_id, ExperimentCreate(
            name="Synthetic repeated pilot", hypothesis="Repeated scores are consistent.",
            submission_ids=[data.submission_id], repetitions=repetitions,
        ), actor=db.get(User, data.instructor_id), settings=settings()).id


def start(data, experiment_id):
    with Session(data.engine) as db:
        start_experiment(db, data.assignment_id, experiment_id, actor=db.get(User, data.instructor_id))


class MockResearchProvider:
    def __init__(self, criterion_id, *, callback=None, error=None):
        self.criterion_id, self.callback, self.error = criterion_id, callback, error
        self.calls = 0

    def generate(self, messages, *, schema):
        self.calls += 1
        if self.callback:
            self.callback()
        if self.error:
            raise self.error
        return ProviderResponse(json.dumps({"criteria": [{
            "criterion_id": str(self.criterion_id), "awarded_marks": 4, "max_marks": 5,
            "explanation": "The small implementation is readable.",
            "evidence": [{"kind": "DIRECT", "line_start": 1, "line_end": 1,
                          "excerpt": "int main()", "description": "The only function is short."}],
            "suggestions": [], "evidence_sufficient": True,
        }]}), request_id="mock-research-request", usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30})


def worker(data, provider):
    from app.llm_grading.worker import LLMGradingWorker
    return LLMGradingWorker(settings(), session_factory=sessionmaker(bind=data.engine, expire_on_commit=False), provider=provider)


def test_postgres_concurrent_experiment_start_is_once_only(research_data):
    data = research_data
    experiment_id = configure(data)
    barrier = threading.Barrier(2, timeout=10)
    def begin():
        with Session(data.engine) as db:
            barrier.wait()
            try:
                start_experiment(db, data.assignment_id, experiment_id, actor=db.get(User, data.instructor_id))
                return 202
            except GradingError as error:
                return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(begin), pool.submit(begin)]
        assert sorted(future.result(timeout=25) for future in futures) == [202, 409]
    with Session(data.engine) as db:
        assert db.get(GradingExperiment, experiment_id).status == "RUNNING"
        assert len(db.scalars(select(LLMGradingRun).where(LLMGradingRun.experiment_id == experiment_id)).all()) == 1
        attempts = db.scalars(select(ExperimentAttempt).join(ExperimentSubmission).where(ExperimentSubmission.experiment_id == experiment_id)).all()
        assert len(attempts) == 3 and sum(item.status == "ENQUEUED" for item in attempts) == 1


def test_postgres_repetitions_have_distinct_runs_and_identical_snapshots(research_data):
    data = research_data
    experiment_id = configure(data)
    start(data, experiment_id)
    provider = MockResearchProvider(data.criterion_id)
    instance = worker(data, provider)
    for _ in range(3):
        assert instance.run_once()
    assert not instance.run_once()
    with Session(data.engine) as db:
        experiment = db.get(GradingExperiment, experiment_id)
        assert experiment.status == "COMPLETED"
        runs = db.scalars(select(LLMGradingRun).where(LLMGradingRun.experiment_id == experiment_id)).all()
        assert len(runs) == len({item.id for item in runs}) == provider.calls == 3
        assert all(item.status == "COMPLETED" and item.llm_raw_score == Decimal("4") for item in runs)
        assert all(item.generation_config == experiment.generation_config and item.rubric_snapshot == experiment.rubric_snapshot for item in runs)
        assert len({item.source_sha256 for item in runs}) == 1
        assert all(item.generation_config.get("api_key") is None for item in runs)


def test_postgres_provider_failures_are_preserved_without_zero_marks(research_data):
    data = research_data
    experiment_id = configure(data, repetitions=2)
    start(data, experiment_id)
    instance = worker(data, MockResearchProvider(data.criterion_id,
        error=ProviderError("PROVIDER_AUTHENTICATION", "Mock provider authentication failure.")))
    assert instance.run_once() and instance.run_once()
    with Session(data.engine) as db:
        assert db.get(GradingExperiment, experiment_id).status == "COMPLETED_WITH_FAILURES"
        runs = db.scalars(select(LLMGradingRun).where(LLMGradingRun.experiment_id == experiment_id)).all()
        assert len(runs) == 2
        assert all(item.status == "FAILED" and item.llm_raw_score is None and not item.results for item in runs)


def test_postgres_changed_rubric_does_not_mix_compatible_and_changed_scores(research_data):
    data = research_data
    experiment_id = configure(data)
    start(data, experiment_id)
    provider = MockResearchProvider(data.criterion_id)
    instance = worker(data, provider)
    assert instance.run_once()
    with Session(data.engine) as db:
        db.get(Rubric, data.criterion_id).max_marks = 10
        db.commit()
    instance.run_once()
    instance.run_once()
    with Session(data.engine) as db:
        runs = db.scalars(select(LLMGradingRun).where(LLMGradingRun.experiment_id == experiment_id)).all()
        assert len(runs) == 3 and provider.calls == 1
        assert sum(item.status == "COMPLETED" for item in runs) == 1
        assert all(item.llm_raw_score is None and item.error_category == "RUBRIC_CHANGED"
                   for item in runs if item.status == "FAILED")
        assert db.get(GradingExperiment, experiment_id).status == "COMPLETED_WITH_FAILURES"


def human_payload(data, score, **overrides):
    return HumanEvaluationCreate.model_validate({
        "criteria": [{"criterion_id": str(data.criterion_id), "awarded_marks": score, "rationale": "Independent human judgement."}],
        "rationale": "Synthetic PostgreSQL annotation fixture.", **overrides,
    })


def test_postgres_human_versions_adjudication_and_database_immutability(research_data):
    data = research_data
    experiment_id = configure(data)
    with Session(data.engine) as db:
        owner = db.get(User, data.instructor_id)
        first = record_human_evaluation(db, data.assignment_id, experiment_id, data.submission_id,
                                       human_payload(data, 2), actor=owner)
        first_id = first.id
        second = record_human_evaluation(db, data.assignment_id, experiment_id, data.submission_id,
                                        human_payload(data, 4), actor=db.get(User, data.ta_id))
        third = record_human_evaluation(db, data.assignment_id, experiment_id, data.submission_id,
            human_payload(data, 3, status="ADJUDICATED", supersedes_id=str(first_id),
                          adjudicates_ids=[str(first_id), str(second.id)]), actor=owner)
        assert third.version == 2 and third.status == "ADJUDICATED"
        assert db.get(HumanEvaluation, first_id).results[0].awarded_marks == Decimal("2")
        assert len(db.scalars(select(HumanEvaluation).where(HumanEvaluation.experiment_id == experiment_id)).all()) == 3
        with pytest.raises(IntegrityError):
            db.execute(update(HumanEvaluation).where(HumanEvaluation.id == first_id).values(rationale="Forbidden overwrite"))
        db.rollback()
        result_id = db.get(HumanEvaluation, first_id).results[0].id
        with pytest.raises(IntegrityError):
            db.execute(update(HumanCriterionResult).where(HumanCriterionResult.id == result_id).values(awarded_marks=0))
        db.rollback()
        assert db.get(HumanEvaluation, first_id).results[0].awarded_marks == Decimal("2")


def test_postgres_concurrent_human_annotations_do_not_overwrite_versions(research_data):
    data = research_data
    experiment_id = configure(data)
    barrier = threading.Barrier(2, timeout=10)
    def annotate(score):
        with Session(data.engine) as db:
            barrier.wait()
            try:
                record_human_evaluation(db, data.assignment_id, experiment_id, data.submission_id,
                                       human_payload(data, score), actor=db.get(User, data.instructor_id))
                return 201
            except GradingError as error:
                return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(annotate, 2), pool.submit(annotate, 4)]
        assert sorted(future.result(timeout=25) for future in futures) == [201, 409]
    with Session(data.engine) as db:
        records = db.scalars(select(HumanEvaluation).where(HumanEvaluation.experiment_id == experiment_id)).all()
        assert len(records) == 1 and records[0].version == 1


def test_postgres_cancellation_fences_an_inflight_provider_response(research_data):
    data = research_data
    experiment_id = configure(data)
    start(data, experiment_id)
    def cancel_during_request():
        with Session(data.engine) as db:
            cancel_experiment(db, data.assignment_id, experiment_id, actor=db.get(User, data.instructor_id))
    provider = MockResearchProvider(data.criterion_id, callback=cancel_during_request)
    assert worker(data, provider).run_once()
    with Session(data.engine) as db:
        experiment = db.get(GradingExperiment, experiment_id)
        assert experiment.status == "CANCELLED" and provider.calls == 1
        assert all(attempt.status == "CANCELLED" for entry in experiment.entries for attempt in entry.attempts)
        run = db.scalars(select(LLMGradingRun).where(LLMGradingRun.experiment_id == experiment_id)).one()
        assert run.status == "FAILED" and run.error_category == "EXPERIMENT_CANCELLED"
        assert run.claim_token is None and run.llm_raw_score is None and not run.results
