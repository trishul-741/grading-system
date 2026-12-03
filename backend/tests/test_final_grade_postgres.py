"""Opt-in PostgreSQL persistence, API, and finalization concurrency tests.

All data is synthetic and additive. Tests require the explicitly configured
grading_concurrency_test database at a supported Phase 12C or 13B revision.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
import os
import threading
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

import test_worker_completion_concurrency as worker_support
from test_worker_completion_concurrency import postgres


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("PHASE12C_FINAL_GRADE_TESTS") != "1",
        reason="Set PHASE12C_FINAL_GRADE_TESTS=1 for the disposable PostgreSQL database",
    ),
]

def _selected_run(data, run_id=None):
    identity = run_id or data.run_id
    return (
        identity if data.kind == "objective" else None,
        identity if data.kind == "llm" else None,
    )


def _finalize(data, run_id=None, *, actor_id=None):
    from app.models import User
    from app.services.final_grade_service import finalize_persisted_grade

    objective_id, llm_id = _selected_run(data, run_id)
    with data.postgres.sessions() as db:
        actor = db.get(User, actor_id or data.instructor_id)
        assert actor is not None
        grade = finalize_persisted_grade(
            db,
            data.assignment_id,
            data.submission_id,
            objective_run_id=objective_id,
            llm_run_id=llm_id,
            actor=actor,
        )
        return grade


def _finalize_in_thread(data, *, run_id=None, actor_id=None):
    from app.models import User
    from app.services.final_grade_service import (
        FinalGradeWorkflowError,
        finalize_persisted_grade,
    )
    from app.services.grade_aggregation_service import GradeAggregationWorkflowError

    objective_id, llm_id = _selected_run(data, run_id)
    with data.postgres.sessions() as db:
        pid = db.scalar(text("SELECT pg_backend_pid()"))
        try:
            grade = finalize_persisted_grade(
                db,
                data.assignment_id,
                data.submission_id,
                objective_run_id=objective_id,
                llm_run_id=llm_id,
                actor=db.get(User, actor_id or data.instructor_id),
            )
        except (FinalGradeWorkflowError, GradeAggregationWorkflowError) as error:
            return "rejected", pid, error.reason_code
        except HTTPException as error:
            return "rejected", pid, f"HTTP_{error.status_code}"
        return "accepted", pid, grade.id


def _finish_worker(data, *, evidence_sufficient=True):
    if data.kind == "objective":
        return worker_support._objective_finish(data)
    if not evidence_sufficient:
        data.llm_evaluation = worker_support._evaluation_for(
            data.llm_job,
            evidence_sufficient=False,
        )
    return worker_support._llm_complete(data)


def _count_final_grades(postgres, submission_id):
    from app.models.final_grade import FinalGrade

    with postgres.sessions() as db:
        return db.scalar(
            select(FinalGrade.id).where(FinalGrade.submission_id == submission_id)
        )


def _install_finalizer_lock_probe(
    monkeypatch,
    *,
    acquired=None,
    pid_ready=None,
    second_pid_ready=None,
    release=None,
    pause_first=False,
):
    import app.services.final_grade_service as module

    original = module.lock_assignment_configuration
    pids = []
    lock = threading.Lock()
    attempts = 0

    def wrapped(db, assignment_id):
        nonlocal attempts
        pid = db.scalar(text("SELECT pg_backend_pid()"))
        with lock:
            attempts += 1
            attempt = attempts
            pids.append(pid)
        if attempt == 1 and pid_ready is not None:
            pid_ready.set()
        if attempt == 2 and second_pid_ready is not None:
            second_pid_ready.set()
        assignment = original(db, assignment_id)
        if attempt == 1 and acquired is not None:
            acquired.set()
        if attempt == 1 and pause_first:
            assert release is not None
            if not release.wait(8):
                raise TimeoutError("Finalization lock synchronization expired")
        return assignment

    monkeypatch.setattr(module, "lock_assignment_configuration", wrapped)
    return pids


def test_postgres_objective_and_llm_finalization_readback_and_historical_idempotency(postgres):
    from app.models import Submission
    from app.models.final_grade import FinalGrade
    from app.models.grade_aggregation import GradeAggregationApproval

    for kind, expected in (("objective", Decimal("100.00")), ("llm", Decimal("80.00"))):
        data = worker_support._prepare(postgres, kind)
        _finish_worker(data)
        grade = _finalize(data)

        assert grade.final_percentage == expected
        assert grade.configuration_version == data.configuration_version
        assert grade.objective_run_id == (data.run_id if kind == "objective" else None)
        assert grade.llm_run_id == (data.run_id if kind == "llm" else None)
        assert grade.finalized_by_id == data.instructor_id
        assert grade.finalized_at is not None
        assert grade.evidence_snapshot["outcome"] == "SUFFICIENT_EVIDENCE"
        assert grade.component_breakdown
        assert "source_code" not in str(grade.component_breakdown)
        assert "prompt" not in str(grade.evidence_snapshot).lower()

        with postgres.sessions() as db:
            persisted = db.get(FinalGrade, grade.id)
            submission = db.get(Submission, data.submission_id)
            approval = db.scalar(
                select(GradeAggregationApproval).where(
                    GradeAggregationApproval.assignment_id == data.assignment_id,
                    GradeAggregationApproval.configuration_version == data.configuration_version,
                )
            )
            assert persisted is not None
            assert persisted.final_percentage == expected
            assert persisted.request_fingerprint == grade.request_fingerprint
            assert persisted.approval_id == approval.id
            assert submission.status == "SUBMITTED"
            original_id = persisted.id

        worker_support._bump_configuration_and_reapprove(data)
        with postgres.sessions() as db:
            from app.models import User
            from app.services.final_grade_service import finalize_persisted_grade
            submission = db.get(Submission, data.submission_id)
            with pytest.raises(HTTPException):
                finalize_persisted_grade(
                    db,
                    data.assignment_id,
                    data.submission_id,
                    objective_run_id=data.run_id if kind == "objective" else None,
                    llm_run_id=data.run_id if kind == "llm" else None,
                    actor=db.get(User, submission.student_id),
                )
        same = _finalize(data)
        assert same.id == original_id
        assert same.configuration_version == data.configuration_version
        assert _count_final_grades(postgres, data.submission_id) == original_id


def test_postgres_finalization_requires_current_approval_and_rechecks_candidates(postgres):
    from app.models import User
    from app.services.final_grade_service import FinalGradeWorkflowError
    from app.services.grade_aggregation_service import (
        GradeAggregationWorkflowError,
        calculate_persisted_grade_candidate,
    )
    from app.services.grading_configuration import (
        advance_grading_configuration_version,
        lock_assignment_configuration,
    )

    data = worker_support._prepare(postgres, "objective")
    _finish_worker(data)
    with postgres.sessions() as db:
        candidate = calculate_persisted_grade_candidate(
            db,
            data.assignment_id,
            data.submission_id,
            objective_run_id=data.run_id,
            llm_run_id=None,
            actor=db.get(User, data.instructor_id),
        )
    assert candidate.candidate.percentage == Decimal("100.00")

    with postgres.sessions() as db:
        assignment = lock_assignment_configuration(db, data.assignment_id)
        advance_grading_configuration_version(assignment)
        db.commit()
    with pytest.raises(GradeAggregationWorkflowError) as missing:
        _finalize(data)
    assert missing.value.reason_code == "MAPPING_APPROVAL_STALE"
    assert _count_final_grades(postgres, data.submission_id) is None

    worker_support._bump_configuration_and_reapprove(data)
    with pytest.raises(GradeAggregationWorkflowError) as stale:
        _finalize(data)
    assert stale.value.reason_code == "OBJECTIVE_RUN_STALE"
    assert _count_final_grades(postgres, data.submission_id) is None

    insufficient = worker_support._prepare(postgres, "llm")
    _finish_worker(insufficient, evidence_sufficient=False)
    with pytest.raises(GradeAggregationWorkflowError) as evidence:
        _finalize(insufficient)
    assert evidence.value.reason_code == "PHASE10_EVIDENCE_INSUFFICIENT"
    assert _count_final_grades(postgres, insufficient.submission_id) is None

    failed = worker_support._prepare(postgres, "objective")
    from app.grading.enums import RunStatus
    worker_support._objective_finish(failed, RunStatus.INCOMPLETE)
    with pytest.raises((GradeAggregationWorkflowError, FinalGradeWorkflowError)):
        _finalize(failed)
    assert _count_final_grades(postgres, failed.submission_id) is None


def test_postgres_final_grade_api_enforces_scope_roles_and_no_student_release(postgres):
    from app.auth.config import AuthSettings, get_auth_settings
    from app.auth.service import issue_session
    from app.database import get_db
    from app.enums import UserRole
    from app.grading.config import (
        ObjectiveGradingSettings,
        get_objective_grading_settings,
    )
    from app.models import AssignmentTAMembership, User
    from app.main import app

    owner_data = worker_support._prepare(postgres, "objective")
    _finish_worker(owner_data)
    _, conflicting_run = _complete_second_objective_run(replace(owner_data))
    admin_data = worker_support._prepare(postgres, "objective")
    _finish_worker(admin_data)

    settings = AuthSettings(
        secret_key="phase12c-postgres-api-test-only-secret-0123456789",
    )
    with postgres.sessions() as db:
        owner = db.get(User, owner_data.instructor_id)
        from app.models import Submission
        student = db.get(Submission, owner_data.submission_id)
        student = db.get(User, student.student_id)
        admin = User(
            name="Synthetic Phase 12C Admin",
            email=f"phase12c-admin-{uuid4().hex}@example.test",
            password_hash="synthetic-test-only",
            role=UserRole.ADMIN,
        )
        ta = User(
            name="Synthetic Phase 12C TA",
            email=f"phase12c-ta-{uuid4().hex}@example.test",
            password_hash="synthetic-test-only",
            role=UserRole.TA,
        )
        unrelated = User(
            name="Synthetic Phase 12C Instructor",
            email=f"phase12c-instructor-{uuid4().hex}@example.test",
            password_hash="synthetic-test-only",
            role=UserRole.INSTRUCTOR,
        )
        db.add_all((admin, ta, unrelated))
        db.flush()
        db.add(AssignmentTAMembership(
            assignment_id=owner_data.assignment_id,
            ta_id=ta.id,
            granted_by=owner.id,
        ))
        db.commit()
        actor_ids = {
            "owner": owner.id,
            "student": student.id,
            "admin": admin.id,
            "ta": ta.id,
            "unrelated": unrelated.id,
        }
        tokens = {}
        for label, identity in actor_ids.items():
            tokens[label] = issue_session(
                db,
                db.get(User, identity),
                settings,
            ).access_token

    previous_overrides = app.dependency_overrides.copy()

    def override_db():
        with postgres.sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_settings] = lambda: settings
    app.dependency_overrides[get_objective_grading_settings] = (
        lambda: ObjectiveGradingSettings(api_enabled=True, environment="development")
    )
    try:
        with TestClient(app) as client:
            owner_path = (
                f"/assignments/{owner_data.assignment_id}/submissions/"
                f"{owner_data.submission_id}/final-grade/"
            )
            admin_path = (
                f"/assignments/{admin_data.assignment_id}/submissions/"
                f"{admin_data.submission_id}/final-grade/"
            )
            owner_headers = {"Authorization": f"Bearer {tokens['owner']}"}
            admin_headers = {"Authorization": f"Bearer {tokens['admin']}"}
            student_headers = {"Authorization": f"Bearer {tokens['student']}"}
            ta_headers = {"Authorization": f"Bearer {tokens['ta']}"}
            unrelated_headers = {"Authorization": f"Bearer {tokens['unrelated']}"}
            owner_run_id = owner_data.run_id

            unauthenticated = client.get(owner_path)
            assert unauthenticated.status_code == 401

            invalid_score = client.post(
                owner_path,
                headers=owner_headers,
                json={
                    "objective_run_id": str(owner_data.run_id),
                    "final_percentage": 100,
                },
            )
            assert invalid_score.status_code == 422
            invalid_evidence = client.post(
                owner_path,
                headers=owner_headers,
                json={
                    "objective_run_id": str(owner_data.run_id),
                    "evidence_sufficient": True,
                },
            )
            assert invalid_evidence.status_code == 422

            owner_created = client.post(
                owner_path,
                headers=owner_headers,
                json={"objective_run_id": str(owner_data.run_id)},
            )
            assert owner_created.status_code == 200, owner_created.text
            assert owner_created.json()["finalized_by_id"] == str(owner_data.instructor_id)
            assert client.get(owner_path, headers=owner_headers).status_code == 200
            assert client.get(owner_path, headers=admin_headers).status_code == 200
            owner_repeated = client.post(
                owner_path,
                headers=owner_headers,
                json={"objective_run_id": str(owner_run_id)},
            )
            assert owner_repeated.status_code == 200
            assert owner_repeated.json()["id"] == owner_created.json()["id"]
            conflict = client.post(
                owner_path,
                headers=owner_headers,
                json={"objective_run_id": str(conflicting_run)},
            )
            assert conflict.status_code == 409

            admin_created = client.post(
                admin_path,
                headers=admin_headers,
                json={"objective_run_id": str(admin_data.run_id)},
            )
            assert admin_created.status_code == 200, admin_created.text
            assert admin_created.json()["finalized_by_id"] == str(actor_ids["admin"])
            assert client.get(admin_path, headers=admin_headers).status_code == 200

            for headers in (ta_headers, student_headers, unrelated_headers):
                assert client.get(owner_path, headers=headers).status_code in {403, 404}
                denied = client.post(
                    owner_path,
                    headers=headers,
                    json={"objective_run_id": str(owner_data.run_id)},
                )
                assert denied.status_code in {403, 404}

            cross_assignment = client.get(
                f"/assignments/{admin_data.assignment_id}/submissions/"
                f"{owner_data.submission_id}/final-grade/",
                headers=owner_headers,
            )
            assert cross_assignment.status_code in {403, 404}

            student_submission = client.get(
                f"/assignments/{owner_data.assignment_id}/submissions/{owner_data.submission_id}",
                headers=student_headers,
            )
            assert student_submission.status_code == 200
            assert "final_grade" not in student_submission.json()
            assert "final_percentage" not in student_submission.json()
            student_run = client.get(
                f"/assignments/{owner_data.assignment_id}/submissions/"
                f"{owner_data.submission_id}/grading-runs/{owner_run_id}",
                headers=student_headers,
            )
            assert student_run.status_code == 200
            assert "final_grade" not in student_run.json()
            assert "final_percentage" not in student_run.json()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_postgres_final_grade_trigger_constraints_and_atomic_rollback(postgres):
    import json
    from app.models import User
    from app.models.final_grade import FinalGrade
    from app.models.grade_aggregation import GradeAggregationApproval
    from app.services.final_grade_service import FinalGradeWorkflowError

    data = worker_support._prepare(postgres, "objective")
    _finish_worker(data)
    grade = _finalize(data)

    def rejected_sql(statement, parameters, constraint=None):
        with postgres.engine.connect() as connection:
            transaction = connection.begin()
            try:
                with pytest.raises(DBAPIError) as caught:
                    connection.execute(text(statement), parameters)
                if constraint is not None:
                    assert caught.value.orig.diag.constraint_name == constraint
            finally:
                transaction.rollback()

    rejected_sql(
        "UPDATE final_grades SET final_percentage = 0 WHERE id = :id",
        {"id": str(grade.id)},
    )
    rejected_sql(
        "DELETE FROM final_grades WHERE id = :id",
        {"id": str(grade.id)},
    )
    rejected_sql(
        """
        INSERT INTO final_grades (
            id, assignment_id, submission_id, final_percentage, objective_run_id,
            llm_run_id, approval_id, configuration_version, configuration_sha256,
            aggregation_policy_version, evidence_contract_version, component_breakdown,
            evidence_snapshot, human_review_snapshot, request_fingerprint, finalized_by_id
        )
        SELECT :new_id, assignment_id, submission_id, final_percentage, objective_run_id,
            llm_run_id, approval_id, configuration_version, configuration_sha256,
            aggregation_policy_version, evidence_contract_version, component_breakdown,
            evidence_snapshot, human_review_snapshot, request_fingerprint, finalized_by_id
        FROM final_grades WHERE id = :id
        """,
        {"new_id": str(uuid4()), "id": str(grade.id)},
        "uq_final_grade_submission",
    )

    destination = worker_support._prepare(postgres, "objective")
    _finish_worker(destination)
    with postgres.sessions() as db:
        approval = db.scalar(
            select(GradeAggregationApproval).where(
                GradeAggregationApproval.assignment_id == destination.assignment_id,
                GradeAggregationApproval.configuration_version == destination.configuration_version,
            )
        )
        bad_identity = {
            "id": str(uuid4()),
            "assignment_id": str(destination.assignment_id),
            "submission_id": str(destination.submission_id),
            "final_percentage": "50.00",
            "objective_run_id": str(destination.run_id),
            "approval_id": str(approval.id),
            "configuration_version": destination.configuration_version,
            "configuration_sha256": grade.configuration_sha256,
            "aggregation_policy_version": grade.aggregation_policy_version,
            "evidence_contract_version": grade.evidence_contract_version,
            "component_breakdown": json.dumps(grade.component_breakdown),
            "evidence_snapshot": json.dumps(grade.evidence_snapshot),
            "human_review_snapshot": json.dumps(grade.human_review_snapshot),
            "request_fingerprint": str(uuid4()).replace("-", "") * 2,
            "finalized_by_id": str(destination.instructor_id),
        }
        bad_identity["request_fingerprint"] = bad_identity["request_fingerprint"][:64]

    value_sql = """
        INSERT INTO final_grades (
            id, assignment_id, submission_id, final_percentage, objective_run_id,
            llm_run_id, approval_id, configuration_version, configuration_sha256,
            aggregation_policy_version, evidence_contract_version, component_breakdown,
            evidence_snapshot, human_review_snapshot, request_fingerprint, finalized_by_id
        ) VALUES (
            :id, :assignment_id, :submission_id, :final_percentage, :objective_run_id,
            NULL, :approval_id, :configuration_version, :configuration_sha256,
            :aggregation_policy_version, :evidence_contract_version,
            CAST(:component_breakdown AS JSON), CAST(:evidence_snapshot AS JSON),
            CAST(:human_review_snapshot AS JSON), :request_fingerprint, :finalized_by_id
        )
    """
    bad_identity["final_percentage"] = "101.00"
    rejected_sql(value_sql, bad_identity, "ck_final_grade_percentage_range")

    bad_identity["id"] = str(uuid4())
    bad_identity["final_percentage"] = "50.00"
    bad_identity["objective_run_id"] = str(grade.objective_run_id)
    rejected_sql(
        value_sql,
        bad_identity,
        "fk_final_grade_objective_run_identity",
    )

    bad_mapping = dict(bad_identity)
    bad_mapping["id"] = str(uuid4())
    bad_mapping["objective_run_id"] = str(destination.run_id)
    bad_mapping["approval_id"] = str(grade.approval_id)
    rejected_sql(
        value_sql,
        bad_mapping,
        "fk_final_grade_approval_identity",
    )

    rejected_sql(
        """
        INSERT INTO final_grades (id, assignment_id, submission_id)
        VALUES (:id, :assignment_id, :submission_id)
        """,
        {
            "id": str(uuid4()),
            "assignment_id": str(destination.assignment_id),
            "submission_id": str(destination.submission_id),
        },
    )

    def fail_final_grade_flush(session, _flush_context, _instances):
        if any(isinstance(item, FinalGrade) for item in session.new):
            raise IntegrityError(
                "synthetic final-grade persistence failure",
                {},
                RuntimeError("test-only injected failure"),
            )

    event.listen(worker_support.TargetSession, "before_flush", fail_final_grade_flush)
    try:
        rollback_data = worker_support._prepare(postgres, "objective")
        _finish_worker(rollback_data)
        with pytest.raises(FinalGradeWorkflowError):
            _finalize(rollback_data)
    finally:
        event.remove(worker_support.TargetSession, "before_flush", fail_final_grade_flush)
    assert _count_final_grades(postgres, rollback_data.submission_id) is None

    with postgres.sessions() as db:
        unchanged = db.get(FinalGrade, grade.id)
        assert unchanged.final_percentage == Decimal("100.00")
        assert unchanged.component_breakdown
        assert unchanged.evidence_snapshot
        assert unchanged.human_review_snapshot


def test_postgres_objective_zero_grade_and_active_run_blocking(postgres):
    from app.grading.enums import TestOutcome
    from app.models.objective_grading import ObjectiveTestResult
    from app.services.grade_aggregation_service import GradeAggregationWorkflowError

    active = worker_support._prepare(postgres, "objective")
    with pytest.raises(GradeAggregationWorkflowError):
        _finalize(active)
    with postgres.sessions() as db:
        assert db.scalar(
            select(ObjectiveTestResult.id).where(
                ObjectiveTestResult.grading_run_id == active.run_id,
            )
        ) is not None
    assert _count_final_grades(postgres, active.submission_id) is None

    with postgres.sessions() as db:
        result = db.scalar(
            select(ObjectiveTestResult).where(
                ObjectiveTestResult.grading_run_id == active.run_id,
            )
        )
        result.outcome = TestOutcome.WRONG_ANSWER
        db.commit()
    worker_support._objective_finish(active)
    grade = _finalize(active)
    assert grade.final_percentage == Decimal("0.00")
    assert grade.component_breakdown[0]["objective_counts"]["passed_tests"] == 0


def _prepare_combined(postgres, *, actor_ids=None, hidden_test=False):
    from app.enums import (
        EvaluationType,
        ProgrammingLanguage,
        TestCategory,
        TestSource,
        TestStatus,
        TestVisibility,
    )
    from app.execution.models import ExecutionResult, ExecutionStatus
    from app.grading.worker import ObjectiveGradingWorker
    from app.llm_grading.worker import LLMGradingWorker
    from app.models import Assignment, Rubric, Submission, TestCase, User
    from app.models.llm_grading import LLMGradingRun
    from app.reliability.evidence import EvidenceSource
    from app.schemas.grade_aggregation import (
        CriterionSourceMappingInput,
        GradeAggregationApprovalCreate,
    )
    from app.services.grade_aggregation_service import (
        approve_grade_aggregation_configuration,
    )
    from app.services.grading_configuration import (
        advance_grading_configuration_version,
    )
    from app.services.llm_grading_service import enqueue_llm_grading
    from app.services.objective_grading_service import enqueue_objective_grading

    data = worker_support._create_fixture(postgres, "objective", actor_ids=actor_ids)
    with postgres.sessions() as db:
        assignment = db.get(Assignment, data.assignment_id)
        instructor = db.get(User, data.instructor_id)
        objective_rubric = db.get(Rubric, data.rubric_id)
        objective_rubric.weight = Decimal("40.00")
        llm_rubric = Rubric(
            assignment_id=data.assignment_id,
            criterion="Synthetic explanation",
            description="Explain the synthetic implementation.",
            max_marks=Decimal("10.00"),
            weight=Decimal("60.00"),
            evaluation_type=EvaluationType.LLM,
        )
        db.add(llm_rubric)
        second_test = TestCase(
            assignment_id=data.assignment_id,
            input="SYNTHETIC_PRIVATE_TEST_INPUT" if hidden_test else "second",
            expected_output="SYNTHETIC_PRIVATE_EXPECTED_OUTPUT" if hidden_test else "not-ok",
            status=TestStatus.APPROVED,
            visibility=TestVisibility.HIDDEN if hidden_test else TestVisibility.PUBLIC,
            source=TestSource.INSTRUCTOR,
            category=TestCategory.NORMAL,
        )
        db.add(second_test)
        db.flush()
        advance_grading_configuration_version(assignment)
        db.flush()
        mappings = (
            CriterionSourceMappingInput(
                criterion_id=objective_rubric.id,
                source=EvidenceSource.OBJECTIVE,
                objective_test_ids=(data.test_case_id, second_test.id),
                semantic_scope_ids=(f"combined-objective-{uuid4()}",),
                semantic_scope_statement="Synthetic objective behavior.",
            ),
            CriterionSourceMappingInput(
                criterion_id=llm_rubric.id,
                source=EvidenceSource.LLM,
                objective_test_ids=(),
                semantic_scope_ids=(f"combined-llm-{uuid4()}",),
                semantic_scope_statement="Synthetic explanation quality.",
            ),
        )
        approval = approve_grade_aggregation_configuration(
            db,
            data.assignment_id,
            GradeAggregationApprovalCreate(
                mappings=mappings,
                semantic_non_overlap_confirmed=True,
            ),
            actor=instructor,
        )
        data.configuration_version = approval.configuration_version

    with postgres.sessions() as db:
        instructor = db.get(User, data.instructor_id)
        objective_run = enqueue_objective_grading(
            db, data.assignment_id, data.submission_id, actor=instructor,
        )
        objective_worker = ObjectiveGradingWorker(db, executor=worker_support._UnusedExecutor())
        assert objective_worker._claim(objective_run.id) == objective_run.id
        objective_job = objective_worker._snapshot(objective_run.id)
        assert len(objective_job.tests) == 2
        assert objective_worker._save_result(
            objective_job,
            objective_job.tests[0],
            ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                exit_code=0,
                stdout="ok",
                execution_time_ms=1,
                compilation_time_ms=1,
                job_id=uuid4(),
            ),
        )
        assert objective_worker._save_result(
            objective_job,
            objective_job.tests[1],
            ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                exit_code=0,
                stdout="ok",
                execution_time_ms=1,
                compilation_time_ms=1,
                job_id=uuid4(),
            ),
        )
        objective_id = objective_run.id
        data.run_id = objective_id
    worker_support._objective_finish(data)

    settings = worker_support._settings()
    token = uuid4()
    with postgres.sessions() as db:
        llm_run = enqueue_llm_grading(
            db,
            data.assignment_id,
            data.submission_id,
            actor=db.get(User, data.instructor_id),
            settings=settings,
        )
        llm_run = db.get(LLMGradingRun, llm_run.id)
        llm_run.status = "RUNNING"
        llm_run.claim_token = token
        llm_run.started_at = datetime.now(timezone.utc)
        db.commit()
        llm_id = llm_run.id
    llm_worker = LLMGradingWorker(
        settings,
        session_factory=postgres.sessions,
        provider=worker_support._UnusedProvider(),
    )
    llm_worker._claims[llm_id] = token
    llm_job = llm_worker._snapshot(llm_id)
    llm_worker._complete(
        llm_job,
        worker_support._evaluation_for(llm_job),
        threading.Event(),
    )
    return data, objective_id, llm_id, approval.id


def test_postgres_combined_finalization_calculates_68_and_keeps_components(postgres):
    from app.models import Submission
    from app.models.final_grade import FinalGrade

    data, objective_id, llm_id, approval_id = _prepare_combined(postgres)
    grade = _finalize_combined(data, objective_id, llm_id)
    assert grade.final_percentage == Decimal("68.00")
    assert grade.objective_run_id == objective_id
    assert grade.llm_run_id == llm_id
    assert grade.approval_id == approval_id
    assert Decimal(grade.component_breakdown[0]["score_percentage"]) == Decimal("50.00")
    assert Decimal(grade.component_breakdown[1]["score_percentage"]) == Decimal("80.00")
    with postgres.sessions() as db:
        persisted = db.get(FinalGrade, grade.id)
        assert persisted.final_percentage == Decimal("68.00")
        assert db.get(Submission, data.submission_id).status == "SUBMITTED"


def _finalize_combined(data, objective_id, llm_id, *, actor_id=None):
    from app.models import User
    from app.services.final_grade_service import finalize_persisted_grade

    with data.postgres.sessions() as db:
        return finalize_persisted_grade(
            db,
            data.assignment_id,
            data.submission_id,
            objective_run_id=objective_id,
            llm_run_id=llm_id,
            actor=db.get(User, actor_id or data.instructor_id),
        )


@pytest.mark.parametrize(
    ("finalizer_first", "expected_outcome"),
    [(True, "accepted"), (False, "rejected")],
    ids=["finalizer-lock-first", "configuration-lock-first"],
)
def test_postgres_finalization_serializes_with_configuration_change(
    postgres, monkeypatch, finalizer_first, expected_outcome,
):
    data = worker_support._prepare(postgres, "objective")
    _finish_worker(data)
    release = threading.Event()
    final_acquired = threading.Event()
    final_pid_ready = threading.Event()
    writer_acquired = threading.Event()
    writer_pid_ready = threading.Event()
    writer_pids = []
    final_pids = _install_finalizer_lock_probe(
        monkeypatch,
        acquired=final_acquired,
        pid_ready=final_pid_ready,
        release=release,
        pause_first=finalizer_first,
    )

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            if finalizer_first:
                final = pool.submit(_finalize_in_thread, data)
                assert final_acquired.wait(6)
                writer = pool.submit(
                    worker_support._config_writer,
                    data,
                    started=threading.Event(),
                    pid_ready=writer_pid_ready,
                    pids=writer_pids,
                    acquired=writer_acquired,
                )
                assert writer_pid_ready.wait(6)
                wait_event = worker_support._wait_for_lock(
                    postgres, writer_pids[0], final_pids[0],
                )
            else:
                writer = pool.submit(
                    worker_support._config_writer,
                    data,
                    started=threading.Event(),
                    pid_ready=writer_pid_ready,
                    pids=writer_pids,
                    acquired=writer_acquired,
                    release=release,
                )
                assert writer_acquired.wait(6)
                final = pool.submit(_finalize_in_thread, data)
                assert final_pid_ready.wait(6)
                wait_event = worker_support._wait_for_lock(
                    postgres, final_pids[0], writer_pids[0],
                )
        finally:
            release.set()
        final_result = final.result(timeout=15)
        writer_result = writer.result(timeout=15)

    assert final_result[0] == expected_outcome
    print(
        f"OVERLAP finalization/configuration final_pid={final_result[1]} "
        f"writer_pid={writer_result[0]} wait_event={wait_event}"
    )
    if finalizer_first:
        assert final_result[2] is not None
        with postgres.sessions() as db:
            from app.models.final_grade import FinalGrade
            grade = db.get(FinalGrade, final_result[2])
            assert grade.configuration_version == data.configuration_version
    else:
        assert final_result[2] in {"MAPPING_APPROVAL_STALE", "OBJECTIVE_RUN_STALE"}
        assert _count_final_grades(postgres, data.submission_id) is None


def _complete_second_objective_run(data):
    first_run_id = data.run_id
    worker_support._prepare_objective(data)
    second_run_id = data.run_id
    assert second_run_id != first_run_id
    worker_support._objective_finish(data)
    return first_run_id, second_run_id


@pytest.mark.parametrize(
    ("conflicting", "expected_second"),
    [(False, "accepted"), (True, "rejected")],
    ids=["identical-selection", "conflicting-selection"],
)
def test_postgres_competing_finalizations_are_idempotent_or_conflict(
    postgres, monkeypatch, conflicting, expected_second,
):
    data = worker_support._prepare(postgres, "objective")
    _finish_worker(data)
    first_run_id = data.run_id
    second_run_id = first_run_id
    if conflicting:
        first_run_id, second_run_id = _complete_second_objective_run(data)

    first_acquired = threading.Event()
    first_pid_ready = threading.Event()
    second_pid_ready = threading.Event()
    release_first = threading.Event()
    pids = _install_finalizer_lock_probe(
        monkeypatch,
        acquired=first_acquired,
        pid_ready=first_pid_ready,
        second_pid_ready=second_pid_ready,
        release=release_first,
        pause_first=True,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            first = pool.submit(_finalize_in_thread, data, run_id=first_run_id)
            assert first_acquired.wait(6)
            second = pool.submit(_finalize_in_thread, data, run_id=second_run_id)
            assert second_pid_ready.wait(6)
            wait_event = worker_support._wait_for_lock(postgres, pids[1], pids[0])
        finally:
            release_first.set()
        first_result = first.result(timeout=15)
        second_result = second.result(timeout=15)

    assert first_result[0] == "accepted"
    assert second_result[0] == expected_second
    if conflicting:
        assert second_result[2] == "FINAL_GRADE_CONFLICT"
    else:
        assert first_result[2] == second_result[2]
    with postgres.sessions() as db:
        count = db.scalar(text(
            "SELECT count(*) FROM final_grades WHERE submission_id = :submission_id",
        ), {"submission_id": str(data.submission_id)})
    assert count == 1
    print(
        f"OVERLAP competing-finalization pids={pids[0]},{pids[1]} "
        f"wait_event={wait_event} conflict={conflicting} final_rows={count}"
    )


@pytest.mark.parametrize("kind", ["objective", "llm"])
@pytest.mark.parametrize(
    ("worker_first", "expected_final"),
    [(True, "accepted"), (False, "rejected")],
    ids=["worker-lock-first", "finalizer-lock-first"],
)
def test_postgres_finalization_serializes_with_worker_completion(
    postgres, monkeypatch, kind, worker_first, expected_final,
):
    data = worker_support._prepare(postgres, kind)
    worker_acquired = threading.Event()
    worker_pid_ready = threading.Event()
    final_acquired = threading.Event()
    final_pid_ready = threading.Event()
    release_worker = threading.Event()
    release_final = threading.Event()
    worker_pids = worker_support._install_worker_lock_pause(
        monkeypatch,
        data,
        acquired=worker_acquired,
        pid_ready=worker_pid_ready,
        release=release_worker,
        pause=worker_first,
    )
    final_pids = _install_finalizer_lock_probe(
        monkeypatch,
        acquired=final_acquired,
        pid_ready=final_pid_ready,
        release=release_final,
        pause_first=not worker_first,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            if worker_first:
                worker = pool.submit(worker_support._worker_operation(data))
                assert worker_acquired.wait(6)
                final = pool.submit(_finalize_in_thread, data)
                assert final_pid_ready.wait(6)
                wait_event = worker_support._wait_for_lock(
                    postgres, final_pids[0], worker_pids[0],
                )
            else:
                final = pool.submit(_finalize_in_thread, data)
                assert final_acquired.wait(6)
                worker = pool.submit(worker_support._worker_operation(data))
                assert worker_pid_ready.wait(6)
                wait_event = worker_support._wait_for_lock(
                    postgres, worker_pids[0], final_pids[0],
                )
        finally:
            release_worker.set()
            release_final.set()
        worker.result(timeout=15)
        final_result = final.result(timeout=15)

    assert final_result[0] == expected_final
    print(
        f"OVERLAP finalization/{kind}-completion pids={final_result[1]},"
        f"{worker_pids[0]} wait_event={wait_event} final={final_result[0]}"
    )
    if worker_first:
        assert _count_final_grades(postgres, data.submission_id) == final_result[2]
    else:
        assert _count_final_grades(postgres, data.submission_id) is None
        retried = _finalize(data)
        assert retried.id is not None
        assert _count_final_grades(postgres, data.submission_id) == retried.id


def _pause_module_assignment_lock(
    monkeypatch,
    module,
    *,
    acquired,
    pid_ready,
    release,
    pause=True,
):
    original = module.lock_assignment_configuration
    pids = []

    def wrapped(db, assignment_id):
        pids.append(db.scalar(text("SELECT pg_backend_pid()")))
        pid_ready.set()
        assignment = original(db, assignment_id)
        acquired.set()
        if pause and not release.wait(8):
            raise TimeoutError("Assignment lock synchronization expired")
        return assignment

    monkeypatch.setattr(module, "lock_assignment_configuration", wrapped)
    return pids


def _create_insufficient_case(data):
    from app.models import User
    from app.reliability.evidence import EvidenceSource
    from app.services.escalation_service import create_escalation_case

    with data.postgres.sessions() as db:
        return create_escalation_case(
            db,
            data.assignment_id,
            data.submission_id,
            required_sources=(EvidenceSource.LLM,),
            required_criteria=(data.rubric_id,),
            llm_run_id=data.run_id,
            actor=db.get(User, data.instructor_id),
        )


def _case_creation_thread(data):
    from app.models import User
    from app.reliability.evidence import EvidenceSource
    from app.services.escalation_service import create_escalation_case

    with data.postgres.sessions() as db:
        pid = db.scalar(text("SELECT pg_backend_pid()"))
        case = create_escalation_case(
            db,
            data.assignment_id,
            data.submission_id,
            required_sources=(EvidenceSource.LLM,),
            required_criteria=(data.rubric_id,),
            llm_run_id=data.run_id,
            actor=db.get(User, data.instructor_id),
        )
        return pid, case.id


def test_postgres_finalization_serializes_with_escalation_case_creation(postgres, monkeypatch):
    import app.services.escalation_service as case_module

    data = worker_support._prepare(postgres, "llm")
    _finish_worker(data, evidence_sufficient=False)
    acquired = threading.Event()
    pid_ready = threading.Event()
    release = threading.Event()
    case_pids = _pause_module_assignment_lock(
        monkeypatch,
        case_module,
        acquired=acquired,
        pid_ready=pid_ready,
        release=release,
    )
    final_pid_ready = threading.Event()
    final_pids = _install_finalizer_lock_probe(
        monkeypatch,
        pid_ready=final_pid_ready,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            case_future = pool.submit(_case_creation_thread, data)
            assert acquired.wait(6)
            final_future = pool.submit(_finalize_in_thread, data)
            assert final_pid_ready.wait(6)
            wait_event = worker_support._wait_for_lock(
                postgres,
                final_pids[0],
                case_pids[0],
            )
        finally:
            release.set()
        case_result = case_future.result(timeout=15)
        final_result = final_future.result(timeout=15)

    assert final_result[0] == "rejected"
    assert final_result[2] == "PHASE10_EVIDENCE_INSUFFICIENT"
    assert _count_final_grades(postgres, data.submission_id) is None
    print(
        f"OVERLAP finalization/escalation-create pids={final_result[1]},"
        f"{case_result[0]} wait_event={wait_event} case_id={case_result[1]}"
    )


def test_postgres_finalization_serializes_with_human_review_transition(postgres, monkeypatch):
    import app.services.escalation_review_service as review_module
    from app.models import User
    from app.reliability.human_review import HumanReviewOutcome
    from app.services.escalation_review_service import (
        assign_escalation_reviewer,
        start_escalation_review,
        submit_escalation_review,
    )

    data = worker_support._prepare(postgres, "llm")
    _finish_worker(data, evidence_sufficient=False)
    case = _create_insufficient_case(data)
    with postgres.sessions() as db:
        owner = db.get(User, data.instructor_id)
        assign_escalation_reviewer(
            db, data.assignment_id, case.id, owner.id, actor=owner,
        )
        start_escalation_review(db, data.assignment_id, case.id, actor=owner)

    transition_acquired = threading.Event()
    transition_pid_ready = threading.Event()
    release = threading.Event()
    transition_pids = _pause_module_assignment_lock(
        monkeypatch,
        review_module,
        acquired=transition_acquired,
        pid_ready=transition_pid_ready,
        release=release,
    )
    final_pid_ready = threading.Event()
    final_pids = _install_finalizer_lock_probe(
        monkeypatch,
        pid_ready=final_pid_ready,
    )

    def submit_review():
        with data.postgres.sessions() as db:
            owner = db.get(User, data.instructor_id)
            return submit_escalation_review(
                db,
                data.assignment_id,
                case.id,
                outcome=HumanReviewOutcome.EVIDENCE_INSUFFICIENT,
                rationale="Synthetic PostgreSQL verification finding.",
                actor=owner,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            review_future = pool.submit(submit_review)
            assert transition_acquired.wait(6), (
                repr(review_future.exception())
                if review_future.done()
                else "review transition did not reach assignment lock"
            )
            final_future = pool.submit(_finalize_in_thread, data)
            assert final_pid_ready.wait(6)
            wait_event = worker_support._wait_for_lock(
                postgres,
                final_pids[0],
                transition_pids[0],
            )
        finally:
            release.set()
        review_result = review_future.result(timeout=15)
        final_result = final_future.result(timeout=15)

    assert review_result["review_submission"]["outcome"] == "EVIDENCE_INSUFFICIENT"
    assert final_result[0] == "rejected"
    assert _count_final_grades(postgres, data.submission_id) is None
    print(
        f"OVERLAP finalization/review-submit pids={final_result[1]},"
        f"{transition_pids[0]} wait_event={wait_event} case={case.id}"
    )


@pytest.mark.parametrize(
    ("finalizer_first", "expected_final"),
    [(True, "accepted"), (False, "rejected")],
    ids=["finalizer-lock-first", "enqueue-lock-first"],
)
def test_postgres_finalization_serializes_with_objective_enqueue_and_submission_status(
    postgres, monkeypatch, finalizer_first, expected_final,
):
    import app.services.objective_grading_service as enqueue_module
    from app.grading.enums import RunStatus
    from app.grading.errors import GradingError
    from app.grading.worker import ObjectiveGradingWorker
    from app.models import ObjectiveGradingRun, Submission
    from app.models import User
    from app.services.objective_grading_service import enqueue_objective_grading

    data = worker_support._prepare(postgres, "objective")
    _finish_worker(data)
    enqueue_acquired = threading.Event()
    enqueue_pid_ready = threading.Event()
    final_acquired = threading.Event()
    final_pid_ready = threading.Event()
    release = threading.Event()
    enqueue_pids = _pause_module_assignment_lock(
        monkeypatch,
        enqueue_module,
        acquired=enqueue_acquired,
        pid_ready=enqueue_pid_ready,
        release=release,
        pause=not finalizer_first,
    )
    final_pids = _install_finalizer_lock_probe(
        monkeypatch,
        acquired=final_acquired,
        pid_ready=final_pid_ready,
        release=release,
        pause_first=finalizer_first,
    )

    def enqueue():
        with data.postgres.sessions() as db:
            try:
                return enqueue_objective_grading(
                    db, data.assignment_id, data.submission_id,
                    actor=db.get(User, data.instructor_id),
                ).id
            except GradingError as error:
                return error

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            if finalizer_first:
                final_future = pool.submit(_finalize_in_thread, data)
                assert final_acquired.wait(6)
                enqueue_future = pool.submit(enqueue)
                assert enqueue_pid_ready.wait(6)
                wait_event = worker_support._wait_for_lock(
                    postgres, enqueue_pids[0], final_pids[0],
                )
            else:
                enqueue_future = pool.submit(enqueue)
                assert enqueue_acquired.wait(6)
                final_future = pool.submit(_finalize_in_thread, data)
                assert final_pid_ready.wait(6)
                wait_event = worker_support._wait_for_lock(
                    postgres, final_pids[0], enqueue_pids[0],
                )
        finally:
            release.set()
        enqueue_result = enqueue_future.result(timeout=15)
        final_result = final_future.result(timeout=15)

    print(
        f"OVERLAP finalization/objective-enqueue pids={final_result[1]},"
        f"{enqueue_pids[0]} wait_event={wait_event} final={final_result[0]}"
    )
    if finalizer_first:
        assert final_result[0] == expected_final
        assert isinstance(enqueue_result, GradingError) and enqueue_result.status_code == 409
        assert enqueue_result.detail == "Finalized submissions cannot be graded again"
        with postgres.sessions() as db:
            assert db.get(Submission, data.submission_id).status == "SUBMITTED"
            assert list(db.scalars(select(ObjectiveGradingRun.id).where(
                ObjectiveGradingRun.submission_id == data.submission_id,
            ))) == [data.run_id]
        assert _count_final_grades(postgres, data.submission_id) == final_result[2]
    else:
        assert not isinstance(enqueue_result, GradingError), enqueue_result
        try:
            assert final_result[0] == expected_final
            with postgres.sessions() as db:
                assert db.get(Submission, data.submission_id).status == "QUEUED"
            assert final_result[2] == "SUBMISSION_STATUS_INELIGIBLE"
            assert _count_final_grades(postgres, data.submission_id) is None
        finally:
            with postgres.sessions() as db:
                worker = ObjectiveGradingWorker(db, executor=worker_support._UnusedExecutor())
                assert worker._claim(enqueue_result) == enqueue_result
            worker_support._objective_finish(replace(data, run_id=enqueue_result), RunStatus.INCOMPLETE)


def _reapprove_after_configuration_change(
    data,
    *,
    acquired,
    pid_ready,
    release,
):
    from app.models import Assignment, Rubric, TestCase, User
    from app.services.grading_configuration import lock_assignment_configuration

    with data.postgres.sessions() as db:
        pid = db.scalar(text("SELECT pg_backend_pid()"))
        assignment = lock_assignment_configuration(db, data.assignment_id)
        pid_ready.set()
        acquired.set()
        if not release.wait(8):
            raise TimeoutError("Mapping reapproval synchronization expired")
        assignment.description = f"Updated synthetic mapping {uuid4().hex}"
        db.flush()
        version = worker_support._approval(
            db,
            assignment,
            db.get(Rubric, data.rubric_id),
            db.get(TestCase, data.test_case_id),
            db.get(User, data.instructor_id),
        )
        return pid, version


@pytest.mark.parametrize(
    ("finalizer_first", "expected_final"),
    [(True, "accepted"), (False, "rejected")],
    ids=["finalizer-lock-first", "reapproval-lock-first"],
)
def test_postgres_finalization_serializes_with_mapping_reapproval(
    postgres, monkeypatch, finalizer_first, expected_final,
):
    import app.services.grading_configuration as configuration_module

    data = worker_support._prepare(postgres, "objective")
    _finish_worker(data)
    final_acquired = threading.Event()
    final_pid_ready = threading.Event()
    writer_acquired = threading.Event()
    writer_pid_ready = threading.Event()
    release = threading.Event()
    final_pids = _install_finalizer_lock_probe(
        monkeypatch,
        acquired=final_acquired,
        pid_ready=final_pid_ready,
        release=release,
        pause_first=finalizer_first,
    )
    writer_pids = _pause_module_assignment_lock(
        monkeypatch,
        configuration_module,
        acquired=writer_acquired,
        pid_ready=writer_pid_ready,
        release=release,
        pause=not finalizer_first,
    )

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            if finalizer_first:
                final = pool.submit(_finalize_in_thread, data)
                assert final_acquired.wait(6)
                writer = pool.submit(
                    _reapprove_after_configuration_change,
                    data,
                    acquired=writer_acquired,
                    pid_ready=writer_pid_ready,
                    release=release,
                )
                assert writer_pid_ready.wait(6)
                wait_event = worker_support._wait_for_lock(
                    postgres, writer_pids[0], final_pids[0],
                )
            else:
                writer = pool.submit(
                    _reapprove_after_configuration_change,
                    data,
                    acquired=writer_acquired,
                    pid_ready=writer_pid_ready,
                    release=release,
                )
                assert writer_acquired.wait(6)
                final = pool.submit(_finalize_in_thread, data)
                assert final_pid_ready.wait(6)
                wait_event = worker_support._wait_for_lock(
                    postgres, final_pids[0], writer_pids[0],
                )
        finally:
            release.set()
        writer_result = writer.result(timeout=15)
        final_result = final.result(timeout=15)

    assert writer_result[1] == data.configuration_version + 1
    assert final_result[0] == expected_final
    print(
        f"OVERLAP finalization/mapping-reapproval final_pid={final_result[1]} "
        f"writer_pid={writer_result[0]} wait_event={wait_event}"
    )
    if finalizer_first:
        assert _count_final_grades(postgres, data.submission_id) == final_result[2]
    else:
        assert final_result[2] == "OBJECTIVE_RUN_STALE"
        assert _count_final_grades(postgres, data.submission_id) is None


