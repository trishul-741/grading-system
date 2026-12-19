"""Opt-in PostgreSQL worker-lock tests; all rows are synthetic and test-owned.

Run from backend in PowerShell; this derives the URL from the root .env without
printing credentials, preserving the connection fields and changing only the DB:

    $env:PHASE12B_TEST_DATABASE_URL = (@'
    from dotenv import dotenv_values
    from sqlalchemy.engine import make_url
    url = make_url(dotenv_values("../.env")["DATABASE_URL"])
    print(url.set(database="grading_concurrency_test").render_as_string(hide_password=False))
    '@ | & "..\\.venv\\Scripts\\python.exe" -).Trim()
    $env:OBJECTIVE_GRADING_TEST_DATABASE_URL = $env:PHASE12B_TEST_DATABASE_URL
    $env:LLM_GRADING_TEST_DATABASE_URL = $env:PHASE12B_TEST_DATABASE_URL
    $env:PHASE12B_WORKER_CONCURRENCY_TESTS = "1"
    Remove-Item Env:EXECUTION_DOCKER_TESTS -ErrorAction SilentlyContinue
    & "..\\.venv\\Scripts\\python.exe" -m pytest -q -s tests\\test_worker_completion_concurrency.py

For the PostgreSQL objective/LLM regression integrations, set
OBJECTIVE_GRADING_INTEGRATION_TESTS=1 and LLM_GRADING_INTEGRATION_TESTS=1,
leave EXECUTION_DOCKER_TESTS unset, then run:

    & "..\\.venv\\Scripts\\python.exe" -m pytest -q -rs tests\\test_objective_integration.py tests\\test_llm_integration.py

The unit/regression subset is:

    & "..\\.venv\\Scripts\\python.exe" -m pytest -q tests\\test_objective_grading.py tests\\test_llm_worker.py tests\\test_llm_validation.py tests\\test_evidence_sufficiency.py tests\\test_evidence_integration.py tests\\test_escalation.py tests\\test_escalation_cases.py tests\\test_escalation_reviews.py tests\\test_grade_aggregation.py tests\\test_grade_aggregation_service.py

The test module refuses every other database and checks current_database() for
each SQLAlchemy session before it can perform fixture writes.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
import threading
import time
from uuid import UUID, uuid4

from dotenv import dotenv_values
import pytest
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("PHASE12B_WORKER_CONCURRENCY_TESTS") != "1",
        reason="Set PHASE12B_WORKER_CONCURRENCY_TESTS=1 with the disposable PostgreSQL URL",
    ),
]

TARGET_DATABASE = "grading_concurrency_test"
SUPPORTED_REVISIONS = frozenset({"f12c9a73b5e1", "c81b27e5d904"})
PROTECTED_DATABASES = {"grading_db", "grading_test"}


class TargetSession(Session):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        database = self.execute(text("SELECT current_database()")).scalar_one()
        if database != TARGET_DATABASE:
            self.close()
            raise RuntimeError("Refusing to use a PostgreSQL session outside the disposable database")


@dataclass
class Postgres:
    engine: Engine
    sessions: sessionmaker


@dataclass
class WorkerFixture:
    postgres: Postgres
    kind: str
    instructor_id: UUID
    assignment_id: UUID
    submission_id: UUID
    rubric_id: UUID
    test_case_id: UUID | None
    configuration_version: int
    run_id: UUID
    llm_worker: object | None = None
    llm_job: object | None = None
    llm_evaluation: object | None = None
    llm_claim_token: UUID | None = None


@pytest.fixture(scope="module")
def postgres():
    with guarded_postgres("PHASE12B_TEST_DATABASE_URL", SUPPORTED_REVISIONS) as database:
        yield database


@contextmanager
def guarded_postgres(url_variable, allowed_revisions):
    database_url = os.getenv(url_variable)
    if not database_url:
        pytest.fail(f"{url_variable} must be explicitly configured", pytrace=False)
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        pytest.fail("Worker concurrency tests require PostgreSQL", pytrace=False)
    if url.database in PROTECTED_DATABASES or url.database != TARGET_DATABASE:
        pytest.fail("Worker concurrency tests only permit grading_concurrency_test", pytrace=False)

    engine = create_engine(
        url,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c statement_timeout=15000 -c lock_timeout=8000",
        },
    )

    @event.listens_for(engine, "connect")
    def verify_new_connection(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("SELECT current_database()")
            if cursor.fetchone()[0] != TARGET_DATABASE:
                raise RuntimeError("Refusing a connection outside the disposable database")
        finally:
            cursor.close()

    sessions = sessionmaker(
        bind=engine,
        class_=TargetSession,
        expire_on_commit=False,
    )
    try:
        with engine.connect() as connection:
            identity = connection.execute(text(
                "SELECT current_database(), (SELECT version_num FROM alembic_version)",
            )).one()
            if identity[0] != TARGET_DATABASE or identity[1] not in allowed_revisions:
                pytest.fail("Disposable database identity or migration revision does not match", pytrace=False)
        yield Postgres(engine, sessions)
    finally:
        engine.dispose()


def _settings():
    from app.llm_grading.config import LLMGradingSettings

    return LLMGradingSettings(
        provider="openai_compatible",
        model="synthetic-concurrency-test",
        api_key="test-only-not-a-credential",
        retry_base_seconds=0,
    )


def _approval(db, assignment, rubric, test_case, instructor):
    from app.reliability.evidence import EvidenceSource
    from app.schemas.grade_aggregation import (
        CriterionSourceMappingInput,
        GradeAggregationApprovalCreate,
    )
    from app.services.grade_aggregation_service import approve_grade_aggregation_configuration

    mapping = CriterionSourceMappingInput(
        criterion_id=rubric.id,
        source=EvidenceSource.OBJECTIVE if test_case is not None else EvidenceSource.LLM,
        objective_test_ids=(test_case.id,) if test_case is not None else (),
        semantic_scope_ids=(f"worker-concurrency-{uuid4()}",),
        semantic_scope_statement="The criterion evaluates one explicitly declared synthetic scope.",
    )
    approval = approve_grade_aggregation_configuration(
        db,
        assignment.id,
        GradeAggregationApprovalCreate(
            mappings=(mapping,),
            semantic_non_overlap_confirmed=True,
        ),
        actor=instructor,
    )
    return approval.configuration_version


def _create_fixture(postgres: Postgres, kind: str, *, actor_ids=None) -> WorkerFixture:
    from app.enums import (
        AssignmentStatus,
        EvaluationType,
        ProgrammingLanguage,
        TestCategory,
        TestSource,
        TestStatus,
        TestVisibility,
        UserRole,
    )
    from app.models import Assignment, Rubric, Submission, TestCase, User

    with postgres.sessions() as db:
        if actor_ids is None:
            instructor = db.scalar(select(User).where(User.role == UserRole.INSTRUCTOR).order_by(User.id).limit(1))
            student = db.scalar(select(User).where(User.role == UserRole.STUDENT).order_by(User.id).limit(1))
        else:
            instructor, student = (db.get(User, identity) for identity in actor_ids)
        if instructor is None or student is None:
            pytest.fail("Disposable database needs an existing instructor and student fixture", pytrace=False)
        assignment = Assignment(
            created_by=instructor.id,
            title=f"Synthetic worker concurrency {uuid4().hex[:12]}",
            description="Synthetic concurrency test assignment.",
            language=ProgrammingLanguage.CPP,
            status=AssignmentStatus.PUBLISHED,
        )
        db.add(assignment)
        db.flush()
        submission = Submission(
            assignment_id=assignment.id,
            student_id=student.id,
            submission_number=1,
            source_code="int main() { return 0; }\n",
            language=ProgrammingLanguage.CPP,
            status="SUBMITTED",
        )
        rubric = Rubric(
            assignment_id=assignment.id,
            criterion="Synthetic correctness",
            description="Synthetic worker concurrency criterion.",
            max_marks=Decimal("10.00"),
            weight=Decimal("100.00"),
            evaluation_type=EvaluationType.TEST if kind == "objective" else EvaluationType.LLM,
        )
        db.add_all((submission, rubric))
        test_case = None
        if kind == "objective":
            test_case = TestCase(
                assignment_id=assignment.id,
                input="",
                expected_output="ok",
                status=TestStatus.APPROVED,
                visibility=TestVisibility.PUBLIC,
                source=TestSource.INSTRUCTOR,
                category=TestCategory.NORMAL,
            )
            db.add(test_case)
        db.flush()
        version = _approval(db, assignment, rubric, test_case, instructor)
        return WorkerFixture(
            postgres=postgres,
            kind=kind,
            instructor_id=instructor.id,
            assignment_id=assignment.id,
            submission_id=submission.id,
            rubric_id=rubric.id,
            test_case_id=test_case.id if test_case is not None else None,
            configuration_version=version,
            run_id=UUID(int=0),
        )


class _UnusedExecutor:
    def execute(self, *_args, **_kwargs):
        raise AssertionError("Concurrency tests do not execute student code")


def _prepare_objective(data: WorkerFixture) -> None:
    from app.execution.models import ExecutionResult, ExecutionStatus
    from app.grading.worker import ObjectiveGradingWorker
    from app.models import User
    from app.services.objective_grading_service import enqueue_objective_grading

    with data.postgres.sessions() as db:
        run = enqueue_objective_grading(
            db,
            data.assignment_id,
            data.submission_id,
            actor=db.get(User, data.instructor_id),
        )
        worker = ObjectiveGradingWorker(db, executor=_UnusedExecutor())
        if worker._claim(run.id) != run.id:
            pytest.fail("Could not claim the synthetic objective run", pytrace=False)
        job = worker._snapshot(run.id)
        if not worker._save_result(
            job,
            job.tests[0],
            ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                exit_code=0,
                stdout="ok",
                execution_time_ms=1,
                compilation_time_ms=1,
                job_id=uuid4(),
            ),
        ):
            pytest.fail("Could not persist the synthetic objective result", pytrace=False)
        data.run_id = run.id


def _evaluation_for(job, *, evidence_sufficient=True):
    from app.llm_grading.validation import validate_response

    evidence = (
        {
            "kind": "DIRECT",
            "line_start": 1,
            "line_end": 1,
            "excerpt": "int main() { return 0; }",
            "description": "The submitted source contains the main function.",
        }
        if evidence_sufficient
        else {
            "kind": "MISSING",
            "line_start": None,
            "line_end": None,
            "excerpt": None,
            "description": "Synthetic evidence is intentionally insufficient.",
        }
    )
    content = json.dumps({"criteria": [{
        "criterion_id": job.rubric[0]["criterion_id"],
        "awarded_marks": 8,
        "max_marks": 10,
        "explanation": "Synthetic validated criterion result.",
        "evidence": [evidence],
        "suggestions": [],
        "evidence_sufficient": evidence_sufficient,
    }]})
    return validate_response(content, job.rubric, job.source)


class _UnusedProvider:
    def generate(self, *_args, **_kwargs):
        raise AssertionError("Concurrency tests must not call an LLM provider")


def _prepare_llm(data: WorkerFixture) -> None:
    from app.models import User
    from app.models.llm_grading import LLMGradingRun
    from app.llm_grading.worker import LLMGradingWorker
    from app.services.llm_grading_service import enqueue_llm_grading

    settings = _settings()
    token = uuid4()
    with data.postgres.sessions() as db:
        run = enqueue_llm_grading(
            db,
            data.assignment_id,
            data.submission_id,
            actor=db.get(User, data.instructor_id),
            settings=settings,
        )
        run = db.get(LLMGradingRun, run.id)
        run.status = "RUNNING"
        run.claim_token = token
        run.started_at = datetime.now(timezone.utc)
        db.commit()
        data.run_id = run.id
        data.llm_claim_token = token
    worker = LLMGradingWorker(
        settings,
        session_factory=data.postgres.sessions,
        provider=_UnusedProvider(),
    )
    worker._claims[data.run_id] = token
    data.llm_worker = worker
    data.llm_job = worker._snapshot(data.run_id)
    data.llm_evaluation = _evaluation_for(data.llm_job)


def _prepare(postgres: Postgres, kind: str, *, actor_ids=None) -> WorkerFixture:
    data = _create_fixture(postgres, kind, actor_ids=actor_ids)
    if kind == "objective":
        _prepare_objective(data)
    else:
        _prepare_llm(data)
    return data


def _objective_finish(data: WorkerFixture, status=None):
    from app.grading.enums import RunStatus
    from app.grading.worker import ObjectiveGradingWorker

    with data.postgres.sessions() as db:
        worker = ObjectiveGradingWorker(db, executor=_UnusedExecutor())
        worker._owned_run_id = data.run_id
        result = worker._finish(
            data.run_id,
            status or RunStatus.COMPLETED,
            "PERSISTENCE" if status == RunStatus.INCOMPLETE else None,
            "Synthetic persistence failure." if status == RunStatus.INCOMPLETE else None,
        )
        return result.status


def _llm_complete(data: WorkerFixture):
    data.llm_worker._complete(data.llm_job, data.llm_evaluation, threading.Event())


def _llm_failure(data: WorkerFixture):
    data.llm_worker._record_response(data.run_id, 5)
    data.llm_worker._fail(data.run_id, "PROVIDER_UNAVAILABLE", "Synthetic provider failure.")


def _worker_operation(data: WorkerFixture, *, failure=False):
    if data.kind == "objective":
        if failure:
            from app.grading.enums import RunStatus

            return lambda: _objective_finish(data, RunStatus.INCOMPLETE)
        return lambda: _objective_finish(data)
    if failure:
        return lambda: _llm_failure(data)
    return lambda: _llm_complete(data)


def _config_writer(data: WorkerFixture, *, started, pid_ready, pids, acquired, release=None):
    from app.services.grading_configuration import (
        advance_grading_configuration_version,
        lock_assignment_configuration,
    )

    with data.postgres.sessions() as db:
        pid = db.scalar(text("SELECT pg_backend_pid()"))
        pids.append(pid)
        pid_ready.set()
        started.set()
        assignment = lock_assignment_configuration(db, data.assignment_id)
        acquired.set()
        if release is not None and not release.wait(8):
            raise TimeoutError("Configuration writer synchronization expired")
        assignment.description = f"Updated synthetic configuration {uuid4().hex}"
        version = advance_grading_configuration_version(assignment)
        db.commit()
        return pid, version


def _wait_for_lock(postgres: Postgres, blocked_pid: int, blocker_pid: int) -> str:
    assert blocked_pid != blocker_pid
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        with postgres.sessions() as db:
            row = db.execute(text(
                "SELECT wait_event_type, wait_event, pg_blocking_pids(pid) "
                "FROM pg_stat_activity WHERE pid = :pid",
            ), {"pid": blocked_pid}).one_or_none()
        if row is not None and row.wait_event_type == "Lock" and blocker_pid in row.pg_blocking_pids:
            return row.wait_event
        time.sleep(0.03)
    raise AssertionError(f"PostgreSQL did not report a lock wait for backend {blocked_pid}")


def _assert_worker_has_not_locked_run(postgres: Postgres, data: WorkerFixture, pid: int) -> None:
    table = "objective_grading_runs" if data.kind == "objective" else "llm_grading_runs"
    with postgres.sessions() as db:
        row_locks = db.scalar(text(
            "SELECT count(*) FROM pg_locks "
            "WHERE pid = :pid AND relation = to_regclass(:table) "
            "AND mode IN ('RowShareLock', 'RowExclusiveLock')",
        ), {"pid": pid, "table": table})
    assert row_locks == 0


def test_concurrent_configuration_writes_do_not_lose_version_increments(postgres):
    data = _create_fixture(postgres, "objective")
    first_started = threading.Event()
    first_pid_ready = threading.Event()
    first_acquired = threading.Event()
    release_first = threading.Event()
    first_pids = []
    second_started = threading.Event()
    second_pid_ready = threading.Event()
    second_acquired = threading.Event()
    second_pids = []

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            first = pool.submit(
                _config_writer,
                data,
                started=first_started,
                pid_ready=first_pid_ready,
                pids=first_pids,
                acquired=first_acquired,
                release=release_first,
            )
            assert first_acquired.wait(6)
            second = pool.submit(
                _config_writer,
                data,
                started=second_started,
                pid_ready=second_pid_ready,
                pids=second_pids,
                acquired=second_acquired,
            )
            assert second_pid_ready.wait(6)
            wait_event = _wait_for_lock(postgres, second_pids[0], first_pids[0])
        finally:
            release_first.set()
        first_result = first.result(timeout=12)
        second_result = second.result(timeout=12)

    assert {first_result[1], second_result[1]} == {
        data.configuration_version + 1,
        data.configuration_version + 2,
    }
    with postgres.sessions() as db:
        from app.models import Assignment
        assert db.get(Assignment, data.assignment_id).grading_config_version == data.configuration_version + 2
    print(
        f"OVERLAP competing-config-writes pids={first_pids[0]},{second_pids[0]} "
        f"wait_event={wait_event} final_version={data.configuration_version + 2}"
    )


def _install_worker_lock_pause(monkeypatch, data, *, acquired, pid_ready, release, pause):
    module = (
        __import__("app.grading.worker", fromlist=["lock_assignment_configuration"])
        if data.kind == "objective"
        else __import__("app.llm_grading.worker", fromlist=["lock_assignment_configuration"])
    )
    original = module.lock_assignment_configuration
    pids = []

    def paused_lock(db, assignment_id):
        pids.append(db.scalar(text("SELECT pg_backend_pid()")))
        pid_ready.set()
        assignment = original(db, assignment_id)
        acquired.set()
        if pause and not release.wait(8):
            raise TimeoutError("Worker lock synchronization expired")
        return assignment

    monkeypatch.setattr(module, "lock_assignment_configuration", paused_lock)
    return pids


def _bump_configuration_and_reapprove(data: WorkerFixture) -> int:
    from app.models import Assignment, Rubric, TestCase, User

    with data.postgres.sessions() as db:
        assignment = db.get(Assignment, data.assignment_id)
        rubric = db.get(Rubric, data.rubric_id)
        test_case = db.get(TestCase, data.test_case_id) if data.test_case_id else None
        actor = db.get(User, data.instructor_id)
        _approval(db, assignment, rubric, test_case, actor)
        return assignment.grading_config_version


def _candidate(data: WorkerFixture):
    from app.models import User
    from app.services.grade_aggregation_service import calculate_persisted_grade_candidate

    with data.postgres.sessions() as db:
        return calculate_persisted_grade_candidate(
            db,
            data.assignment_id,
            data.submission_id,
            objective_run_id=data.run_id if data.kind == "objective" else None,
            llm_run_id=data.run_id if data.kind == "llm" else None,
            actor=db.get(User, data.instructor_id),
        )


def _assert_stale_candidate(data: WorkerFixture, expected_reason: str) -> None:
    from app.services.grade_aggregation_service import GradeAggregationWorkflowError

    with pytest.raises(GradeAggregationWorkflowError) as caught:
        _candidate(data)
    assert caught.value.reason_code == expected_reason


@pytest.mark.parametrize("kind", ["objective", "llm"])
@pytest.mark.parametrize("worker_first", [True, False], ids=["worker-lock-first", "config-lock-first"])
def test_worker_completion_serializes_with_configuration_mutation_and_preserves_staleness(
    postgres, monkeypatch, kind, worker_first,
):
    data = _prepare(postgres, kind)
    worker_acquired = threading.Event()
    worker_pid_ready = threading.Event()
    writer_started = threading.Event()
    writer_pid_ready = threading.Event()
    writer_acquired = threading.Event()
    writer_pids = []
    release_worker = threading.Event()
    release_writer = threading.Event()
    worker_pids = _install_worker_lock_pause(
        monkeypatch, data, acquired=worker_acquired, pid_ready=worker_pid_ready,
        release=release_worker, pause=worker_first,
    )
    worker_operation = _worker_operation(data)

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            if worker_first:
                worker_future = pool.submit(worker_operation)
                assert worker_acquired.wait(6)
                writer_future = pool.submit(
                    _config_writer, data, started=writer_started, pid_ready=writer_pid_ready,
                    pids=writer_pids, acquired=writer_acquired,
                )
                assert writer_started.wait(6)
                assert writer_pid_ready.wait(6)
                writer_pid = writer_pids[0]
                wait_event = _wait_for_lock(postgres, writer_pid, worker_pids[0])
            else:
                writer_future = pool.submit(
                    _config_writer, data, started=writer_started, pid_ready=writer_pid_ready,
                    pids=writer_pids, acquired=writer_acquired,
                    release=release_writer,
                )
                assert writer_acquired.wait(6)
                worker_future = pool.submit(worker_operation)
                assert worker_pid_ready.wait(6)
                assert writer_pid_ready.wait(6)
                wait_event = _wait_for_lock(postgres, worker_pids[0], writer_pids[0])
                _assert_worker_has_not_locked_run(postgres, data, worker_pids[0])
        finally:
            release_worker.set()
            release_writer.set()
        worker_future.result(timeout=12)
        writer_result = writer_future.result(timeout=12)

    assert writer_result[1] == data.configuration_version + 1
    print(
        f"OVERLAP {kind}-completion/configuration "
        f"worker_pid={worker_pids[0]} writer_pid={writer_result[0]} wait_event={wait_event}"
    )
    with postgres.sessions() as db:
        from app.models import Assignment, Submission
        if kind == "objective":
            from app.models.objective_grading import ObjectiveGradingRun
            run = db.get(ObjectiveGradingRun, data.run_id)
        else:
            from app.models.llm_grading import LLMGradingRun
            run = db.get(LLMGradingRun, data.run_id)
        assert run.status == ("COMPLETED")
        assert run.configuration_version == data.configuration_version
        assert db.get(Assignment, data.assignment_id).grading_config_version == data.configuration_version + 1
        assert db.get(Submission, data.submission_id).status == "SUBMITTED"

    assert _bump_configuration_and_reapprove(data) == data.configuration_version + 2
    _assert_stale_candidate(data, "OBJECTIVE_RUN_STALE" if kind == "objective" else "LLM_RUN_STALE")


def _install_candidate_lock_pause(monkeypatch, data, *, acquired, pid_ready, release, pause):
    import app.services.grade_aggregation_service as aggregation_module

    original = aggregation_module.lock_assignment_configuration
    pids = []

    def paused_lock(db, assignment_id):
        pids.append(db.scalar(text("SELECT pg_backend_pid()")))
        pid_ready.set()
        assignment = original(db, assignment_id)
        acquired.set()
        if pause and not release.wait(8):
            raise TimeoutError("Candidate lock synchronization expired")
        return assignment

    monkeypatch.setattr(aggregation_module, "lock_assignment_configuration", paused_lock)
    return pids


@pytest.mark.parametrize("kind", ["objective", "llm"])
@pytest.mark.parametrize("candidate_first", [True, False], ids=["candidate-lock-first", "worker-lock-first"])
def test_candidate_assessment_and_worker_completion_serialize(
    postgres, monkeypatch, kind, candidate_first,
):
    data = _prepare(postgres, kind)
    candidate_acquired = threading.Event()
    candidate_pid_ready = threading.Event()
    worker_acquired = threading.Event()
    worker_pid_ready = threading.Event()
    release_candidate = threading.Event()
    release_worker = threading.Event()
    candidate_pids = _install_candidate_lock_pause(
        monkeypatch, data, acquired=candidate_acquired, pid_ready=candidate_pid_ready,
        release=release_candidate, pause=candidate_first,
    )
    worker_pids = _install_worker_lock_pause(
        monkeypatch, data, acquired=worker_acquired, pid_ready=worker_pid_ready,
        release=release_worker, pause=not candidate_first,
    )

    def assess():
        from app.services.grade_aggregation_service import GradeAggregationWorkflowError

        try:
            return ("accepted", _candidate(data))
        except GradeAggregationWorkflowError as error:
            return ("rejected", error.reason_code)

    worker_operation = _worker_operation(data)
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            if candidate_first:
                candidate_future = pool.submit(assess)
                assert candidate_acquired.wait(6)
                worker_future = pool.submit(worker_operation)
                assert worker_pid_ready.wait(6)
                wait_event = _wait_for_lock(postgres, worker_pids[0], candidate_pids[0])
                _assert_worker_has_not_locked_run(postgres, data, worker_pids[0])
            else:
                worker_future = pool.submit(worker_operation)
                assert worker_acquired.wait(6)
                candidate_future = pool.submit(assess)
                assert candidate_pid_ready.wait(6)
                wait_event = _wait_for_lock(postgres, candidate_pids[0], worker_pids[0])
        finally:
            release_candidate.set()
            release_worker.set()
        worker_future.result(timeout=12)
        candidate_result = candidate_future.result(timeout=12)

    print(
        f"OVERLAP {kind}-candidate/completion "
        f"candidate_pid={candidate_pids[0]} worker_pid={worker_pids[0]} "
        f"wait_event={wait_event} candidate={candidate_result[0]}"
    )
    if candidate_first:
        assert candidate_result[0] == "rejected"
        result = _candidate(data)
    else:
        assert candidate_result[0] == "accepted"
        result = candidate_result[1]
    assert result.candidate.percentage == (Decimal("100.00") if kind == "objective" else Decimal("80.00"))
    with postgres.sessions() as db:
        from app.models import Submission
        assert db.get(Submission, data.submission_id).status == "SUBMITTED"


@pytest.mark.parametrize("kind", ["objective", "llm"])
def test_competing_completion_attempts_are_serialized_and_idempotent(
    postgres, monkeypatch, kind,
):
    data = _prepare(postgres, kind)
    first_acquired = threading.Event()
    second_pid_ready = threading.Event()
    release_first = threading.Event()
    pids = []
    lock_counter = 0
    lock_counter_guard = threading.Lock()
    module = (
        __import__("app.grading.worker", fromlist=["lock_assignment_configuration"])
        if kind == "objective"
        else __import__("app.llm_grading.worker", fromlist=["lock_assignment_configuration"])
    )
    original = module.lock_assignment_configuration

    def coordinated_lock(db, assignment_id):
        nonlocal lock_counter
        pid = db.scalar(text("SELECT pg_backend_pid()"))
        with lock_counter_guard:
            lock_counter += 1
            attempt = lock_counter
        pids.append(pid)
        if attempt == 2:
            second_pid_ready.set()
        assignment = original(db, assignment_id)
        if attempt == 1:
            first_acquired.set()
            if not release_first.wait(8):
                raise TimeoutError("First completion lock synchronization expired")
        return assignment

    monkeypatch.setattr(module, "lock_assignment_configuration", coordinated_lock)
    operation = _worker_operation(data)

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            first = pool.submit(operation)
            assert first_acquired.wait(6)
            second = pool.submit(operation)
            assert second_pid_ready.wait(6)
            wait_event = _wait_for_lock(postgres, pids[1], pids[0])
            _assert_worker_has_not_locked_run(postgres, data, pids[1])
        finally:
            release_first.set()
        first.result(timeout=12)
        second.result(timeout=12)

    print(f"OVERLAP duplicate-{kind}-completion pids={pids} wait_event={wait_event}")
    with postgres.sessions() as db:
        if kind == "objective":
            from app.models.objective_grading import ObjectiveGradingRun, ObjectiveTestResult
            run = db.get(ObjectiveGradingRun, data.run_id)
            assert run.status.value == "COMPLETED"
            rows = list(db.scalars(select(ObjectiveTestResult.id).where(
                ObjectiveTestResult.grading_run_id == data.run_id,
            )))
            assert len(rows) == 1
        else:
            from app.models.llm_grading import LLMGradingRun, LLMCriterionResult
            run = db.get(LLMGradingRun, data.run_id)
            assert run.status == "COMPLETED"
            rows = list(db.scalars(select(LLMCriterionResult).where(
                LLMCriterionResult.run_id == data.run_id,
            )))
            assert len(rows) == 1


@pytest.mark.parametrize("kind", ["objective", "llm"])
@pytest.mark.parametrize("worker_first", [True, False], ids=["worker-lock-first", "config-lock-first"])
def test_failure_and_retry_persistence_serialize_with_configuration(
    postgres, monkeypatch, kind, worker_first,
):
    data = _prepare(postgres, kind)
    worker_acquired = threading.Event()
    worker_pid_ready = threading.Event()
    writer_started = threading.Event()
    writer_pid_ready = threading.Event()
    writer_acquired = threading.Event()
    writer_pids = []
    release_worker = threading.Event()
    release_writer = threading.Event()
    worker_pids = _install_worker_lock_pause(
        monkeypatch, data, acquired=worker_acquired, pid_ready=worker_pid_ready,
        release=release_worker, pause=worker_first,
    )
    worker_operation = _worker_operation(data, failure=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            if worker_first:
                worker_future = pool.submit(worker_operation)
                assert worker_acquired.wait(6)
                writer_future = pool.submit(
                    _config_writer, data, started=writer_started, pid_ready=writer_pid_ready,
                    pids=writer_pids, acquired=writer_acquired,
                )
                assert writer_started.wait(6)
                assert writer_pid_ready.wait(6)
                writer_pid = writer_pids[0]
                wait_event = _wait_for_lock(postgres, writer_pid, worker_pids[0])
            else:
                writer_future = pool.submit(
                    _config_writer, data, started=writer_started, pid_ready=writer_pid_ready,
                    pids=writer_pids, acquired=writer_acquired,
                    release=release_writer,
                )
                assert writer_acquired.wait(6)
                worker_future = pool.submit(worker_operation)
                assert worker_pid_ready.wait(6)
                assert writer_pid_ready.wait(6)
                writer_pid = writer_pids[0]
                wait_event = _wait_for_lock(postgres, worker_pids[0], writer_pid)
                _assert_worker_has_not_locked_run(postgres, data, worker_pids[0])
        finally:
            release_worker.set()
            release_writer.set()
        worker_future.result(timeout=12)
        writer_result = writer_future.result(timeout=12)

    print(
        f"OVERLAP {kind}-failure/configuration worker_pid={worker_pids[0]} "
        f"writer_pid={writer_result[0]} wait_event={wait_event}"
    )
    with postgres.sessions() as db:
        if kind == "objective":
            from app.grading.enums import RunStatus
            from app.models.objective_grading import ObjectiveGradingRun
            run = db.get(ObjectiveGradingRun, data.run_id)
            assert run.status == RunStatus.INCOMPLETE
            assert run.correctness_percentage is None
        else:
            from app.models.llm_grading import LLMGradingRun
            run = db.get(LLMGradingRun, data.run_id)
            assert run.status == "FAILED"
            assert run.request_duration_ms == 5
            assert run.llm_raw_score is None and not run.results
        assert run.configuration_version == data.configuration_version
