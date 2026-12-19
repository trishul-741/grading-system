"""Controlled PostgreSQL release races using only test-owned grading records."""

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, text, update

from app.grading import worker as objective_worker
from app.grading.enums import RunStatus
from app.grading.errors import GradingError
from app.llm_grading import worker as llm_worker
from app.models import Assignment, FinalGrade, GradeRelease, Submission, User
from app.models.llm_grading import LLMCriterionResult, LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun, ObjectiveTestResult
from app.reliability.human_review import HumanReviewOutcome
from app.schemas.assignment import AssignmentUpdate
from app.services import assignment_service
from app.services import escalation_review_service as review_service
from app.services import escalation_service, final_grade_service, grade_release_service
from app.services import grading_configuration as configuration
from app.services import llm_grading_service, objective_grading_service
from app.services.student_grade_service import get_student_released_grade

import test_final_grade_postgres as finalization
import test_grade_release_postgres as releases
import test_grade_release_api_postgres as api_support
import test_grade_release_service as review_fixtures
import test_worker_completion_concurrency as fixtures


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("PHASE13D_RELEASE_CONCURRENCY_TESTS") != "1",
        reason="Set PHASE13D_RELEASE_CONCURRENCY_TESTS=1 for disposable PostgreSQL verification",
    ),
]


@pytest.fixture(scope="module")
def postgres():
    with fixtures.guarded_postgres("PHASE13D_RELEASE_TEST_DATABASE_URL", {"c81b27e5d904"}) as database:
        yield database


def _race(data, monkeypatch, label, first, second, *modules, expect_wait=True):
    """Pause the first action after its real assignment lock, then observe its waiter."""
    acquired, proceed, second_ready = (threading.Event() for _ in range(3))
    participants = threading.local()
    pids = {}

    def instrument(original):
        def lock(db, assignment_id):
            assignment = original(db, assignment_id)
            if assignment_id == data.assignment_id and participants.role == "first" and not acquired.is_set():
                acquired.set()
                assert proceed.wait(8), "Assignment lock gate expired"
            return assignment
        return lock

    def run(role, operation):
        participants.role = role
        with data.postgres.sessions() as db:
            pids[role] = db.scalar(text("SELECT pg_backend_pid()"))
            if role == "second":
                second_ready.set()
            try:
                return operation(db)
            except (GradingError, HTTPException) as error:
                return error

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as pool:
        for module in set(modules):
            patch.setattr(module, "lock_assignment_configuration", instrument(module.lock_assignment_configuration))
        one = pool.submit(run, "first", first)
        try:
            assert acquired.wait(6), one.result(timeout=0) if one.done() else "First action did not acquire assignment lock"
            two = pool.submit(run, "second", second)
            assert second_ready.wait(5)
            assert pids["first"] != pids["second"]
            if expect_wait:
                wait = fixtures._wait_for_lock(data.postgres, pids["second"], pids["first"])
            else:
                two.result(timeout=5)
                wait = "none (denied while lock held)"
        finally:
            proceed.set()
        results = one.result(timeout=16), two.result(timeout=16)
    outcomes = [
        f"{result.status_code}:{getattr(result, 'reason_code', result.detail)}"
        if isinstance(result, (HTTPException, GradingError)) else "accepted"
        for result in results
    ]
    print(f"OVERLAP {label} first_pid={pids['first']} second_pid={pids['second']} wait={wait} outcomes={outcomes}")
    return results


def _release(data, grade_id, *, actor_id=None):
    return lambda db: releases._release(db, data, grade_id, actor_id=actor_id).id


def _finalize(data):
    return lambda db: final_grade_service.finalize_persisted_grade(
        db, data.assignment_id, data.submission_id,
        objective_run_id=data.run_id if data.kind == "objective" else None,
        llm_run_id=data.run_id if data.kind == "llm" else None,
        actor=db.get(User, data.instructor_id),
    ).id


def _completed(postgres, kind):
    data = fixtures._prepare(postgres, kind)
    finalization._finish_worker(data)
    return data


def _reason(error, expected):
    assert isinstance(error, GradingError), error
    assert error.reason_code == expected


def _check(data, *, final_ids, release_ids, status):
    with data.postgres.sessions() as db:
        assert db.get(Submission, data.submission_id).status == status
        assert list(db.scalars(select(FinalGrade.id).where(FinalGrade.submission_id == data.submission_id))) == final_ids
        assert releases._release_ids(db, data) == release_ids
        for release_id in release_ids:
            assert db.get(GradeRelease, release_id).final_grade_id == final_ids[0]


@pytest.mark.parametrize("mode", ["identical", "conflicting", "unauthorized"])
def test_competing_releases(postgres, monkeypatch, mode):
    data, grade = releases._finalized(postgres)
    with postgres.sessions() as db:
        student = db.get(Submission, data.submission_id).student_id
    release = _release(data, grade.id)
    challenger = _release(
        data, uuid4() if mode == "conflicting" else grade.id,
        actor_id=student if mode == "unauthorized" else None,
    )
    first, second = _race(data, monkeypatch, mode, release, challenger, grade_release_service,
                          expect_wait=mode != "unauthorized")
    if mode == "identical":
        assert first == second
    elif mode == "conflicting":
        _reason(second, "GRADE_RELEASE_CONFLICT")
    else:
        assert isinstance(second, HTTPException) and second.status_code == 403
    _check(data, final_ids=[grade.id], release_ids=[first], status="GRADED")


@pytest.mark.parametrize("ordering", ["release-first", "finalize-first", "rollback"])
def test_release_and_finalization(postgres, monkeypatch, ordering):
    data = _completed(postgres, "objective")
    grade_id = uuid4()
    monkeypatch.setattr(final_grade_service, "uuid4", lambda: grade_id)
    finalize, release = _finalize(data), _release(data, grade_id)

    def failed_finalize(db):
        @event.listens_for(db, "after_flush_postexec", once=True)
        def fail_after_insert(session, _context):
            assert session.get(FinalGrade, grade_id) is not None
            session.execute(text("SELECT 1 / 0"))
        return finalize(db)

    first, second = {
        "release-first": (release, finalize),
        "finalize-first": (finalize, release),
        "rollback": (failed_finalize, release),
    }[ordering]
    one, two = _race(data, monkeypatch, ordering, first, second, final_grade_service, grade_release_service)
    if ordering == "release-first":
        _reason(one, "FINAL_GRADE_NOT_FOUND")
        assert two == grade_id
        _check(data, final_ids=[grade_id], release_ids=[], status="SUBMITTED")
    elif ordering == "rollback":
        _reason(one, "FINAL_GRADE_STORAGE_UNAVAILABLE")
        _reason(two, "FINAL_GRADE_NOT_FOUND")
        _check(data, final_ids=[], release_ids=[], status="SUBMITTED")
    else:
        assert one == grade_id
        _check(data, final_ids=[grade_id], release_ids=[two], status="GRADED")


def _enqueue(data, kind):
    def enqueue(db):
        actor = db.get(User, data.instructor_id)
        if kind == "objective":
            return objective_grading_service.enqueue_objective_grading(
                db, data.assignment_id, data.submission_id, actor=actor,
            ).id
        return llm_grading_service.enqueue_llm_grading(
            db, data.assignment_id, data.submission_id, actor=actor, settings=fixtures._settings(),
        ).id
    return enqueue


def _run_model(kind):
    return ObjectiveGradingRun if kind == "objective" else LLMGradingRun


def _run_ids(db, data, kind):
    model = _run_model(kind)
    return set(db.scalars(select(model.id).where(model.submission_id == data.submission_id)))


def _retire_enqueue_fixture(data, queued_id):
    """Retire only the fresh test run, keeping the shared queue untouched."""
    if data.kind == "objective":
        with data.postgres.sessions() as db:
            worker = objective_worker.ObjectiveGradingWorker(db, executor=fixtures._UnusedExecutor())
            assert worker._claim(queued_id) == queued_id
            worker._finish(queued_id, RunStatus.INCOMPLETE, "PERSISTENCE", "Synthetic test teardown")
    else:
        with data.postgres.sessions() as db:
            run = db.get(LLMGradingRun, queued_id)
            assert run.submission_id == data.submission_id and run.status == "QUEUED"
            run.status = "FAILED"
            run.completed_at = datetime.now(timezone.utc)
            db.commit()


@pytest.mark.parametrize("kind", ["objective", "llm"])
@pytest.mark.parametrize("enqueue_first", [False, True], ids=["finalize-first", "enqueue-first"])
def test_finalization_and_enqueue(postgres, monkeypatch, kind, enqueue_first):
    data = _completed(postgres, kind)
    enqueue, finalize = _enqueue(data, kind), _finalize(data)
    service = objective_grading_service if kind == "objective" else llm_grading_service
    first, second = (enqueue, finalize) if enqueue_first else (finalize, enqueue)
    one, two = _race(data, monkeypatch, f"finalize/{kind}-enqueue enqueue_first={enqueue_first}",
                     first, second, service, final_grade_service)
    grade, queued = (two, one) if enqueue_first else (one, two)
    if enqueue_first:
        try:
            with postgres.sessions() as db:
                assert _run_ids(db, data, kind) == {data.run_id, queued}
                if kind == "llm" and not isinstance(grade, GradingError):
                    releases._reject(db, data, grade, "ACTIVE_GRADING_WORK")
                    pytest.fail("LLM enqueue and finalization both committed while the new run was QUEUED")
            expected = "SUBMISSION_STATUS_INELIGIBLE" if kind == "objective" else "ACTIVE_GRADING_WORK"
            _reason(grade, expected)
            _check(data, final_ids=[], release_ids=[],
                   status="QUEUED" if kind == "objective" else "SUBMITTED")
        finally:
            _retire_enqueue_fixture(data, queued)
    else:
        assert isinstance(queued, GradingError) and queued.status_code == 409
        assert queued.detail == "Finalized submissions cannot be graded again"
        _check(data, final_ids=[grade], release_ids=[], status="SUBMITTED")
        with postgres.sessions() as db:
            assert _run_ids(db, data, kind) == {data.run_id}


@pytest.mark.parametrize("kind", ["objective", "llm"])
@pytest.mark.parametrize("enqueue_first", [False, True], ids=["release-first", "enqueue-first"])
def test_release_and_enqueue(postgres, monkeypatch, kind, enqueue_first):
    data, grade = releases._finalized(postgres, kind)
    enqueue, release = _enqueue(data, kind), _release(data, grade.id)
    service = objective_grading_service if kind == "objective" else llm_grading_service
    first, second = (enqueue, release) if enqueue_first else (release, enqueue)
    one, two = _race(data, monkeypatch, f"release/{kind}-enqueue enqueue_first={enqueue_first}",
                     first, second, service, grade_release_service)
    release_id, rejected = (two, one) if enqueue_first else (one, two)
    assert isinstance(rejected, GradingError) and rejected.status_code == 409
    _check(data, final_ids=[grade.id], release_ids=[release_id], status="GRADED")
    with postgres.sessions() as db:
        assert _run_ids(db, data, kind) == {data.run_id}


def _row_fields(row):
    return {column.key: getattr(row, column.key) for column in row.__table__.columns}


def _active_fixture(data, *, queued=False):
    """Model retained active work that predates a finalized record."""
    model = _run_model(data.kind)
    active_id, token = uuid4(), uuid4()
    with data.postgres.sessions() as db:
        fields = _row_fields(db.get(model, data.run_id))
        fields.update(id=active_id, completed_at=None, started_at=datetime.now(timezone.utc))
        if data.kind == "objective":
            fields.update(status=RunStatus.QUEUED if queued else RunStatus.RUNNING,
                          passed_tests=0, failed_tests=0, correctness_percentage=None)
        else:
            fields.update(status="RUNNING", claim_token=token, validated_criterion_count=0,
                          llm_raw_score=None, llm_maximum_score=None, llm_percentage=None)
        db.add(model(**fields))
        db.flush()
        if data.kind == "objective":
            result = db.scalar(select(ObjectiveTestResult).where(ObjectiveTestResult.grading_run_id == data.run_id))
            fields = _row_fields(result)
            fields.update(id=uuid4(), grading_run_id=active_id)
            db.add(ObjectiveTestResult(**fields))
        db.commit()
    return active_id, token


def _finish_active(data, active_id, token, *, failed=False):
    if data.kind == "objective":
        def finish(db):
            worker = objective_worker.ObjectiveGradingWorker(db, executor=fixtures._UnusedExecutor())
            worker._owned_run_id = active_id
            return worker._finish(
                active_id, RunStatus.INCOMPLETE if failed else RunStatus.COMPLETED,
                "PERSISTENCE" if failed else None, "Synthetic worker failure" if failed else None,
            ).status
        return finish

    if not failed:
        snapshot_worker = llm_worker.LLMGradingWorker(
            fixtures._settings(), session_factory=data.postgres.sessions, provider=fixtures._UnusedProvider(),
        )
        snapshot_worker._claims[active_id] = token
        job = snapshot_worker._snapshot(active_id)
        evaluation = fixtures._evaluation_for(job)

    def finish(db):
        worker = llm_worker.LLMGradingWorker(
            fixtures._settings(), session_factory=lambda: db, provider=fixtures._UnusedProvider(),
        )
        worker._claims[active_id] = token
        if failed:
            worker._fail(active_id, "PERSISTENCE", "Synthetic worker failure")
        else:
            worker._complete(job, evaluation, threading.Event())
    return finish


@pytest.mark.parametrize("kind", ["objective", "llm"])
@pytest.mark.parametrize("failed", [False, True], ids=["completion", "failure"])
@pytest.mark.parametrize("worker_first", [False, True], ids=["release-first", "worker-first"])
def test_release_and_owned_worker_terminal_write(postgres, monkeypatch, kind, failed, worker_first):
    data, grade = releases._finalized(postgres, kind)
    active_id, token = _active_fixture(data)
    finish = _finish_active(data, active_id, token, failed=failed)
    release = _release(data, grade.id)
    first, second = (finish, release) if worker_first else (release, finish)
    module = objective_worker if kind == "objective" else llm_worker
    one, two = _race(data, monkeypatch, f"{kind} failed={failed} worker_first={worker_first}",
                     first, second, module, grade_release_service)
    outcome = two if worker_first else one
    if not worker_first:
        _reason(outcome, "ACTIVE_GRADING_WORK")
        _check(data, final_ids=[grade.id], release_ids=[], status="SUBMITTED")
        with postgres.sessions() as db:
            outcome = release(db)
    _check(data, final_ids=[grade.id], release_ids=[outcome], status="GRADED")
    with postgres.sessions() as db:
        active = db.get(_run_model(kind), active_id)
        expected = ("INCOMPLETE" if kind == "objective" else "FAILED") if failed else "COMPLETED"
        assert active.status == expected
        assert len(active.results) == (0 if kind == "llm" and failed else 1)
        assert db.get(FinalGrade, grade.id).component_breakdown == grade.component_breakdown
    # A delayed duplicate terminal write against the same owned identity is harmless.
    with postgres.sessions() as db:
        if kind == "objective" or failed:
            finish(db)
    _check(data, final_ids=[grade.id], release_ids=[outcome], status="GRADED")


@pytest.mark.parametrize("worker_first", [False, True], ids=["release-first", "claim-first"])
def test_release_and_scoped_objective_claim(postgres, monkeypatch, worker_first):
    data, grade = releases._finalized(postgres)
    active_id, token = _active_fixture(data, queued=True)

    def claim(db):
        worker = objective_worker.ObjectiveGradingWorker(db, executor=fixtures._UnusedExecutor())
        return worker._claim(active_id)

    release = _release(data, grade.id)
    first, second = (claim, release) if worker_first else (release, claim)
    one, two = _race(data, monkeypatch, f"objective claim worker_first={worker_first}",
                     first, second, objective_worker, grade_release_service)
    claimed, rejected = (one, two) if worker_first else (two, one)
    assert claimed == active_id
    _reason(rejected, "ACTIVE_GRADING_WORK")
    with postgres.sessions() as db:
        _finish_active(data, active_id, token)(db)
        release_id = release(db)
    _check(data, final_ids=[grade.id], release_ids=[release_id], status="GRADED")


@pytest.mark.parametrize("mutation_first", [False, True], ids=["release-first", "configuration-first"])
def test_release_and_configuration(postgres, monkeypatch, mutation_first):
    data, grade = releases._finalized(postgres)
    release = _release(data, grade.id)
    changed = "Phase 13D.4 synthetic configuration mutation"

    def mutate(db):
        assignment = assignment_service.update_assignment(
            db, db.get(Assignment, data.assignment_id), AssignmentUpdate(description=changed),
            actor=db.get(User, data.instructor_id),
        )
        return assignment.grading_config_version

    first, second = (mutate, release) if mutation_first else (release, mutate)
    one, two = _race(data, monkeypatch, f"configuration mutation_first={mutation_first}",
                     first, second, assignment_service, grade_release_service)
    version, release_id = (one, two) if mutation_first else (two, one)
    _check(data, final_ids=[grade.id], release_ids=[release_id], status="GRADED")
    with postgres.sessions() as db:
        assignment = db.get(Assignment, data.assignment_id)
        assert version == assignment.grading_config_version == grade.configuration_version + 1
        assert assignment.description == changed
        persisted = db.get(FinalGrade, grade.id)
        assert persisted.configuration_version == grade.configuration_version
        assert persisted.configuration_sha256 == grade.configuration_sha256
        assert persisted.component_breakdown == grade.component_breakdown
        assert db.get(GradeRelease, release_id).feedback_snapshot["final_percentage"] == "100.00"


def _reviewable_grade(postgres):
    data, grade = releases._finalized(postgres, "llm")
    # Model a later evidence downgrade on this fresh run. Finalized history stays immutable.
    weak = fixtures._evaluation_for(data.llm_job, evidence_sufficient=False).criteria[0]
    with postgres.sessions() as db:
        result = db.scalar(select(LLMCriterionResult).where(LLMCriterionResult.run_id == data.run_id))
        result.evidence = [item.model_dump(mode="json") for item in weak.evidence]
        result.evidence_sufficient = False
        db.commit()
    return data, grade


def _create_case(data):
    return lambda db: escalation_service.create_escalation_case(
        db, data.assignment_id, data.submission_id,
        required_sources=("LLM",), required_criteria=(data.rubric_id,),
        llm_run_id=data.run_id, actor=db.get(User, data.instructor_id),
    )


def _review_transition(data, case_id, step, outcome=HumanReviewOutcome.EVIDENCE_SUFFICIENT):
    service, args, options = {
        "assign": (review_service.assign_escalation_reviewer, (data.instructor_id,), {}),
        "start": (review_service.start_escalation_review, (), {}),
        "submit": (review_service.submit_escalation_review, (), {
            "outcome": outcome, "rationale": "Synthetic Phase 13D.4 review finding",
        }),
        "resolve": (review_service.resolve_escalation_review, (), {}),
    }[step]
    return lambda db: service(
        db, data.assignment_id, case_id, *args, actor=db.get(User, data.instructor_id), **options,
    )


@pytest.mark.parametrize("case_first", [False, True], ids=["release-first", "case-first"])
def test_release_and_escalation_creation(postgres, monkeypatch, case_first):
    data, grade = _reviewable_grade(postgres)
    release, create = _release(data, grade.id), _create_case(data)
    first, second = (create, release) if case_first else (release, create)
    one, two = _race(data, monkeypatch, f"escalation case_first={case_first}", first, second,
                     grade_release_service, escalation_service)
    case, released = (one, two) if case_first else (two, one)
    assert case.selected_llm_run_id == data.run_id
    if case_first:
        _reason(released, "APPLICABLE_REVIEW_NOT_RESOLVED")
        _check(data, final_ids=[grade.id], release_ids=[], status="SUBMITTED")
    else:
        before = api_support._stored_state(postgres, data)
        with postgres.sessions() as db:
            for step in ("assign", "start", "submit", "resolve"):
                _review_transition(data, case.id, step, HumanReviewOutcome.INCONCLUSIVE)(db)
            assert release(db) == released
        _check(data, final_ids=[grade.id], release_ids=[released], status="GRADED")
        assert api_support._stored_state(postgres, data) == before


@pytest.mark.parametrize("step", ["assign", "start", "submit", "resolve", "resolve-adverse"])
@pytest.mark.parametrize("review_first", [False, True], ids=["release-first", "review-first"])
def test_release_and_review_transitions(postgres, monkeypatch, step, review_first):
    data, grade = _reviewable_grade(postgres)
    target = step.split("-")[0]
    sequence = ("assign", "start", "submit", "resolve")
    outcome = HumanReviewOutcome.INCONCLUSIVE if step == "resolve-adverse" else HumanReviewOutcome.EVIDENCE_SUFFICIENT
    expected_state = {"assign": "ASSIGNED", "start": "IN_REVIEW", "submit": "REVIEW_SUBMITTED", "resolve": "RESOLVED"}
    with postgres.sessions() as db:
        case_id = _create_case(data)(db).id
        for previous in sequence[:sequence.index(target)]:
            _review_transition(data, case_id, previous, outcome)(db)
    release, review = _release(data, grade.id), _review_transition(data, case_id, target, outcome)
    first, second = (review, release) if review_first else (release, review)
    one, two = _race(data, monkeypatch, f"review {step} review_first={review_first}",
                     first, second, grade_release_service, review_service)
    result, released = (one, two) if review_first else (two, one)
    assert result["review_state"] == expected_state[target]
    if review_first and step == "resolve":
        _check(data, final_ids=[grade.id], release_ids=[released], status="GRADED")
    else:
        reason = "APPLICABLE_REVIEW_ADVERSE" if review_first and step == "resolve-adverse" else "APPLICABLE_REVIEW_NOT_RESOLVED"
        _reason(released, reason)
        _check(data, final_ids=[grade.id], release_ids=[], status="SUBMITTED")


def test_concurrent_sufficient_review_does_not_clear_second_case(postgres, monkeypatch):
    data, grade = _reviewable_grade(postgres)
    with postgres.sessions() as db:
        case = _create_case(data)(db)
        for step in ("assign", "start", "submit"):
            _review_transition(data, case.id, step)(db)
        other_case = review_fixtures._add_case(
            db, releases._review_context(db, data, grade), db.get(User, data.instructor_id),
            key_suffix=str(uuid4()), reason_codes=case.reason_codes,
        )
    release = _release(data, grade.id)
    resolved, rejected = _race(
        data, monkeypatch, "resolve with second applicable case",
        _review_transition(data, case.id, "resolve"), release, review_service, grade_release_service,
    )
    assert resolved["review_state"] == "RESOLVED"
    _reason(rejected, "APPLICABLE_REVIEW_NOT_RESOLVED")
    _check(data, final_ids=[grade.id], release_ids=[], status="SUBMITTED")
    with postgres.sessions() as db:
        for step in ("assign", "start", "submit", "resolve"):
            _review_transition(data, other_case.id, step)(db)
        release_id = release(db)
        assert len(db.get(GradeRelease, release_id).eligibility_snapshot["applicable_reviews"]) == 2


@pytest.mark.parametrize("mutation_first", [False, True], ids=["release-first", "status-first"])
def test_release_and_conditional_status_mutation(postgres, monkeypatch, mutation_first):
    data, grade = releases._finalized(postgres)
    release = _release(data, grade.id)

    def mutate(db):
        configuration.lock_assignment_configuration(db, data.assignment_id)
        count = db.execute(update(Submission).where(
            Submission.id == data.submission_id, Submission.status == "SUBMITTED",
        ).values(status="FAILED")).rowcount
        db.commit()
        return count

    first, second = (mutate, release) if mutation_first else (release, mutate)
    one, two = _race(data, monkeypatch, f"submission status mutation_first={mutation_first}",
                     first, second, configuration, grade_release_service)
    changed, released = (one, two) if mutation_first else (two, one)
    if mutation_first:
        assert changed == 1
        _reason(released, "SUBMISSION_STATUS_INELIGIBLE")
        _check(data, final_ids=[grade.id], release_ids=[], status="FAILED")
    else:
        assert changed == 0
        _check(data, final_ids=[grade.id], release_ids=[released], status="GRADED")
        with postgres.sessions() as db:
            assert release(db) == released


def test_late_objective_completion_preserves_graded(postgres, monkeypatch):
    data, grade = releases._finalized(postgres)
    release = _release(data, grade.id)
    with postgres.sessions() as db:
        original = release(db)
    # Model a delayed owned worker using a fresh synthetic run only; a valid
    # release cannot originally commit while this run is active.
    active, token = _active_fixture(data)
    retry, completed = _race(
        data, monkeypatch, "idempotent release / late objective write", release,
        _finish_active(data, active, token), grade_release_service, objective_worker,
    )
    assert retry == original
    assert completed == RunStatus.COMPLETED
    _check(data, final_ids=[grade.id], release_ids=[original], status="GRADED")


@pytest.mark.parametrize("rollback", [False, True], ids=["commit", "rollback"])
def test_concurrent_student_visibility(postgres, rollback):
    data, grade = releases._finalized(postgres)
    flushed, proceed = threading.Event(), threading.Event()
    after_writer = threading.Event()
    before_commit = threading.Barrier(3, timeout=8)
    pids = {}

    def write():
        with postgres.sessions() as db:
            pids["writer"] = db.scalar(text("SELECT pg_backend_pid()"))

            @event.listens_for(db, "after_flush_postexec", once=True)
            def pause(session, _context):
                assert len(releases._release_ids(session, data)) == 1
                assert session.get(Submission, data.submission_id).status == "GRADED"
                flushed.set()
                assert proceed.wait(8)
                if rollback:
                    session.execute(text("SELECT 1 / 0"))

            try:
                return _release(data, grade.id)(db)
            except GradingError as error:
                return error

    def read(label):
        with postgres.sessions() as db:
            pids[label] = db.scalar(text("SELECT pg_backend_pid()"))
            assert db.scalar(text("SHOW transaction_isolation")) == "read committed"
            actor = db.get(User, db.get(Submission, data.submission_id).student_id)

            def retrieve():
                return get_student_released_grade(db, data.assignment_id, data.submission_id, actor=actor)

            with pytest.raises(HTTPException) as before:
                retrieve()
            assert (before.value.status_code, before.value.detail) == (404, "Released grade not found")
            before_commit.wait()
            assert after_writer.wait(8)
            if rollback:
                with pytest.raises(HTTPException) as after:
                    retrieve()
                assert (after.value.status_code, after.value.detail) == (404, "Released grade not found")
                return None
            return retrieve().model_dump(mode="json")

    with ThreadPoolExecutor(max_workers=3) as pool:
        writer = pool.submit(write)
        try:
            assert flushed.wait(6)
            readers = [pool.submit(read, label) for label in ("reader1", "reader2")]
            before_commit.wait()
            assert len(set(pids.values())) == 3
            proceed.set()
            released = writer.result(timeout=12)
            before_reads = None if rollback else api_support._stored_state(postgres, data)
        finally:
            proceed.set()
            after_writer.set()
        responses = [reader.result(timeout=12) for reader in readers]
    print(f"VISIBILITY rollback={rollback} pids={pids} before=404,404 after={'404,404' if rollback else '200,200'}")
    if rollback:
        _reason(released, "GRADE_RELEASE_STORAGE_UNAVAILABLE")
        assert responses == [None, None]
        _check(data, final_ids=[grade.id], release_ids=[], status="SUBMITTED")
    else:
        expected = api_support._student_body(data, "100.00", (1, 0, 1))
        assert responses == [expected, expected]
        assert api_support._stored_state(postgres, data) == before_reads
        _check(data, final_ids=[grade.id], release_ids=[released], status="GRADED")
