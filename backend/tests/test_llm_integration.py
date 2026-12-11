"""Opt-in real PostgreSQL persistence/claiming with a mocked external provider.

The database must already be migrated. Only fresh test-owned UUID rows are
inserted/deleted. No model quality or real-provider availability is claimed.
"""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import threading
from uuid import UUID, uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from dotenv import dotenv_values
import pytest
from sqlalchemy import create_engine, delete, inspect, select, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.enums import AssignmentStatus, EvaluationType, ProgrammingLanguage, UserRole


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("LLM_GRADING_INTEGRATION_TESTS") != "1",
        reason="Not run: set LLM_GRADING_INTEGRATION_TESTS=1 with migrated PostgreSQL",
    ),
]


@pytest.fixture(scope="module")
def llm_postgres_engine() -> Iterator[Engine]:
    backend = Path(__file__).resolve().parents[1]
    database_url = os.getenv("LLM_GRADING_TEST_DATABASE_URL") or dotenv_values(
        backend.parent / ".env",
    ).get("DATABASE_URL")
    if not database_url or make_url(database_url).get_backend_name() != "postgresql":
        pytest.fail("LLM integration requires a configured PostgreSQL database", pytrace=False)
    engine = create_engine(
        database_url, pool_pre_ping=True,
        connect_args={"connect_timeout": 5,
                      "options": "-c statement_timeout=15000 -c lock_timeout=10000"},
    )
    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            assert inspector.has_table("llm_grading_runs"), "Run Alembic upgrade head first"
            assert inspector.has_table("llm_criterion_results"), "Run Alembic upgrade head first"
            actual = set(connection.execute(text("SELECT version_num FROM alembic_version")).scalars())
            expected = set(ScriptDirectory.from_config(Config(str(backend / "alembic.ini"))).get_heads())
            assert actual == expected, "PostgreSQL must be at the current migration head"
            assert any(index["name"] == "uq_llm_active_submission" and index["unique"]
                       for index in inspector.get_indexes("llm_grading_runs"))
    except SQLAlchemyError:
        engine.dispose()
        pytest.fail("Configured PostgreSQL integration database is unavailable", pytrace=False)
    try:
        yield engine
    finally:
        engine.dispose()


@dataclass(frozen=True)
class LLMDataset:
    engine: Engine
    instructor_id: UUID
    student_id: UUID
    assignment_id: UUID
    submission_id: UUID
    criterion_id: UUID


@pytest.fixture
def llm_dataset(llm_postgres_engine) -> Iterator[LLMDataset]:
    from app.models import Assignment, Rubric, Submission, User
    from app.models.llm_grading import LLMGradingRun, LLMCriterionResult, LLMProviderQuota

    data = LLMDataset(llm_postgres_engine, *(uuid4() for _ in range(5)))
    marker = uuid4().hex
    with Session(data.engine) as db:
        assert db.scalar(select(LLMGradingRun.id).where(
            LLMGradingRun.status.in_(["QUEUED", "RUNNING"]),
        ).limit(1)) is None, "Use a PostgreSQL test database with an empty LLM queue and no other workers"
    try:
        with Session(data.engine) as db:
            db.add_all([
                User(id=data.instructor_id, name="LLM Integration Instructor",
                     email=f"instructor-{marker}@llm.example.test", password_hash="test-only",
                     role=UserRole.INSTRUCTOR),
                User(id=data.student_id, name="LLM Integration Student",
                     email=f"student-{marker}@llm.example.test", password_hash="test-only",
                     role=UserRole.STUDENT),
            ])
            db.flush()
            db.add(Assignment(
                id=data.assignment_id, created_by=data.instructor_id,
                title="LLM integration test-owned assignment", description="Implement a small function.",
                constraints="Use descriptive names.", language=ProgrammingLanguage.CPP,
                status=AssignmentStatus.PUBLISHED,
            ))
            db.flush()
            db.add_all([
                Rubric(id=data.criterion_id, assignment_id=data.assignment_id,
                       criterion="Readability", description="Use clear identifiers.",
                       max_marks=Decimal("5.00"), weight=Decimal("100.00"),
                       evaluation_type=EvaluationType.LLM),
                Submission(id=data.submission_id, assignment_id=data.assignment_id,
                           student_id=data.student_id, submission_number=1,
                           source_code="int main(){return 0;}", language=ProgrammingLanguage.CPP,
                           status="SUBMITTED"),
            ])
            db.commit()
        yield data
    finally:
        with Session(data.engine) as db:
            owned_runs = select(LLMGradingRun.id).where(LLMGradingRun.submission_id == data.submission_id)
            db.execute(delete(LLMCriterionResult).where(LLMCriterionResult.run_id.in_(owned_runs)))
            db.execute(delete(LLMGradingRun).where(LLMGradingRun.submission_id == data.submission_id))
            db.execute(delete(Rubric).where(Rubric.assignment_id == data.assignment_id))
            db.execute(delete(Submission).where(Submission.id == data.submission_id))
            db.execute(delete(Assignment).where(Assignment.id == data.assignment_id))
            db.execute(delete(User).where(User.id.in_([data.instructor_id, data.student_id])))
            scope = worker(data, MockProvider(data.criterion_id))._quota_scope
            db.execute(delete(LLMProviderQuota).where(LLMProviderQuota.scope_key == scope))
            db.commit()


def settings():
    from app.llm_grading.config import LLMGradingSettings
    return LLMGradingSettings(
        provider="openai_compatible", model="mock-model-for-integration", api_key="test-only-secret",
        retry_base_seconds=0,
    )


def queue(data):
    from app.models import User
    from app.services.llm_grading_service import enqueue_llm_grading
    with Session(data.engine) as db:
        return enqueue_llm_grading(
            db, data.assignment_id, data.submission_id,
            actor=db.get(User, data.instructor_id), settings=settings(),
        ).id


class MockProvider:
    def __init__(self, criterion_id):
        self.criterion_id = criterion_id
        self.calls = 0

    def generate(self, messages, *, schema):
        from app.llm_grading.provider import ProviderResponse
        self.calls += 1
        return ProviderResponse(content=json.dumps({"criteria": [{
            "criterion_id": str(self.criterion_id), "awarded_marks": 4, "max_marks": 5,
            "explanation": "The implementation is small and directly readable.",
            "evidence": [{"kind": "DIRECT", "line_start": 1, "line_end": 1,
                          "excerpt": "int main()", "description": "A single small function is present."}],
            "suggestions": ["Add a short purpose comment if the implementation becomes complex."],
            "evidence_sufficient": True,
        }]}), request_id="mock-postgres-request", usage={"total_tokens": 30})


def worker(data, provider):
    from app.llm_grading.worker import LLMGradingWorker
    return LLMGradingWorker(
        settings(), session_factory=sessionmaker(bind=data.engine, expire_on_commit=False),
        provider=provider,
    )


def test_postgres_concurrent_llm_enqueue_keeps_one_active_run(llm_dataset):
    from app.grading.errors import GradingError
    from app.models import User
    from app.models.llm_grading import LLMGradingRun
    from app.services.llm_grading_service import enqueue_llm_grading

    barrier = threading.Barrier(2, timeout=10)

    def queue_once():
        with Session(llm_dataset.engine) as db:
            barrier.wait()
            try:
                run = enqueue_llm_grading(
                    db, llm_dataset.assignment_id, llm_dataset.submission_id,
                    actor=db.get(User, llm_dataset.instructor_id), settings=settings(),
                )
                return "accepted", run.id
            except GradingError as exc:
                return "rejected", exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [future.result(timeout=25) for future in [pool.submit(queue_once), pool.submit(queue_once)]]
    assert sorted(outcome[0] for outcome in outcomes) == ["accepted", "rejected"]
    assert next(value for outcome, value in outcomes if outcome == "rejected") == 409
    with Session(llm_dataset.engine) as db:
        assert len(list(db.scalars(select(LLMGradingRun).where(
            LLMGradingRun.submission_id == llm_dataset.submission_id,
            LLMGradingRun.status.in_(["QUEUED", "RUNNING"]),
        )))) == 1


@pytest.mark.parametrize("active_status", ["QUEUED", "RUNNING"])
def test_postgres_partial_unique_index_rejects_direct_overlap(llm_dataset, active_status):
    from app.models.llm_grading import LLMGradingRun

    identity = queue(llm_dataset)
    with Session(llm_dataset.engine) as db:
        original = db.get(LLMGradingRun, identity)
        original.status = active_status
        if active_status == "RUNNING":
            original.started_at = datetime.now(timezone.utc)
            original.claim_token = uuid4()
        db.commit()
        fields = {
            column.name: getattr(original, column.name)
            for column in LLMGradingRun.__table__.columns
            if column.name not in {"id", "status", "started_at", "claim_token"}
        }
        db.add(LLMGradingRun(id=uuid4(), status="QUEUED", **fields))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
        assert db.get(LLMGradingRun, identity).status == active_status


def test_postgres_workers_claim_exactly_once_and_persist_results(llm_dataset):
    from app.models import Submission
    from app.models.llm_grading import LLMGradingRun

    identity = queue(llm_dataset)
    first_provider = MockProvider(llm_dataset.criterion_id)
    first, second = worker(llm_dataset, first_provider), worker(llm_dataset, MockProvider(llm_dataset.criterion_id))
    barrier = threading.Barrier(2, timeout=10)

    def claim(instance):
        barrier.wait()
        return instance.claim_next()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(claim, instance) for instance in (first, second)]
        claimed = [future.result(timeout=25) for future in futures]
    assert claimed.count(identity) == 1 and claimed.count(None) == 1
    owner = first if claimed[0] == identity else second
    owner.process_run(identity)
    with Session(llm_dataset.engine) as db:
        run = db.get(LLMGradingRun, identity)
        assert run.status == "COMPLETED"
        assert run.llm_raw_score == Decimal("4.00")
        assert run.llm_maximum_score == Decimal("5.00")
        assert run.llm_percentage == Decimal("80.000")
        assert len(run.results) == run.validated_criterion_count == 1
        assert run.results[0].evidence[0]["line_start"] == 1
        assert db.get(Submission, llm_dataset.submission_id).status == "SUBMITTED"


def test_postgres_worker_skips_locked_queued_row(llm_dataset):
    from app.models.llm_grading import LLMGradingRun

    identity = queue(llm_dataset)
    with Session(llm_dataset.engine) as locked:
        locked.scalar(select(LLMGradingRun).where(LLMGradingRun.id == identity).with_for_update())
        assert worker(llm_dataset, MockProvider(llm_dataset.criterion_id)).claim_next() is None
    instance = worker(llm_dataset, MockProvider(llm_dataset.criterion_id))
    assert instance.claim_next() == identity


def test_postgres_rubric_snapshot_survives_edit_and_delete(llm_dataset):
    from app.models import Rubric
    from app.models.llm_grading import LLMGradingRun

    identity = queue(llm_dataset)
    with Session(llm_dataset.engine) as db:
        rubric = db.get(Rubric, llm_dataset.criterion_id)
        rubric.criterion, rubric.max_marks = "Replacement criterion", Decimal("99.00")
        db.commit()
        db.delete(rubric)
        db.commit()
    assert worker(llm_dataset, MockProvider(llm_dataset.criterion_id)).run_once()
    with Session(llm_dataset.engine) as db:
        run = db.get(LLMGradingRun, identity)
        assert run.status == "COMPLETED"
        assert run.results[0].name == "Readability"
        assert run.results[0].max_marks == Decimal("5.00")


def test_postgres_stale_worker_recovery_keeps_null_scores(llm_dataset):
    from app.models.llm_grading import LLMGradingRun

    identity = queue(llm_dataset)
    instance = worker(llm_dataset, MockProvider(llm_dataset.criterion_id))
    assert instance.claim_next() == identity
    with Session(llm_dataset.engine) as db:
        run = db.get(LLMGradingRun, identity)
        run.started_at = datetime.now(timezone.utc) - timedelta(seconds=settings().stale_after_seconds + 10)
        db.commit()
    assert instance.recover_stale_runs() >= 1
    with Session(llm_dataset.engine) as db:
        run = db.get(LLMGradingRun, identity)
        assert run.status == "QUEUED" and run.error_category == "WORKER_INTERRUPTED"
        assert run.llm_raw_score is None and not run.results


def test_postgres_deferred_retry_keeps_evidence_and_run_identity(llm_dataset, monkeypatch):
    import app.llm_grading.worker as worker_module
    from app.llm_grading.errors import ProviderError
    from app.models.llm_grading import LLMGradingRun

    now = datetime.now(timezone.utc) + timedelta(seconds=1)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(worker_module, "datetime", Clock)
    identity = queue(llm_dataset)

    class Provider(MockProvider):
        def generate(self, messages, *, schema):
            if self.calls == 0:
                self.calls += 1
                raise ProviderError("PROVIDER_RATE_LIMIT", "limited", True, 120,
                                    http_status=429, request_id="original-429-request")
            return super().generate(messages, schema=schema)

    provider = Provider(llm_dataset.criterion_id)
    assert worker(llm_dataset, provider).run_once()
    restarted = worker(llm_dataset, provider)
    assert not restarted.run_once()
    now += timedelta(seconds=120)
    assert restarted.run_once()
    with Session(llm_dataset.engine) as db:
        run = db.get(LLMGradingRun, identity)
        assert run.status == "COMPLETED" and run.attempt_count == 2
        assert run.attempts[0].http_status == 429
        assert run.attempts[0].request_id == "original-429-request"
        assert run.attempts[1].outcome == "VALIDATED"
        assert len(run.results) == 1
    assert not restarted.run_once()
    assert provider.calls == 2
