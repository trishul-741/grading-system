"""Opt-in release verification on the disposable PostgreSQL database."""

import os
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, text
from sqlalchemy.exc import DBAPIError

from app.grading.enums import RunStatus, TestOutcome as ObjectiveOutcome
from app.grading.errors import GradingError
from app.models import Assignment, FinalGrade, GradeRelease, Rubric, Submission, User
from app.models.llm_grading import LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun, ObjectiveTestResult
from app.reliability.human_review import HumanReviewOutcome
from app.services.grade_release_service import GradeReleaseWorkflowError, release_persisted_grade
from app.services.grading_configuration import advance_grading_configuration_version
from app.services.llm_grading_service import enqueue_llm_grading
from app.services.objective_grading_service import enqueue_objective_grading
from app.services.student_feedback_service import FEEDBACK_POLICY_VERSION

import test_final_grade_postgres as finalization
import test_grade_release_service as reviews
import test_worker_completion_concurrency as fixtures


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("PHASE13D_RELEASE_POSTGRES_TESTS") != "1",
        reason="Set PHASE13D_RELEASE_POSTGRES_TESTS=1 for disposable PostgreSQL verification",
    ),
]


@pytest.fixture(scope="module")
def postgres():
    with fixtures.guarded_postgres("PHASE13D_RELEASE_TEST_DATABASE_URL", {"c81b27e5d904"}) as database:
        yield database


def _finalized(postgres, kind="objective", *, zero=False, actor_ids=None):
    data = fixtures._prepare(postgres, kind, actor_ids=actor_ids)
    if kind == "objective":
        if zero:
            with postgres.sessions() as db:
                result = db.scalar(select(ObjectiveTestResult).where(
                    ObjectiveTestResult.grading_run_id == data.run_id,
                ))
                result.outcome = ObjectiveOutcome.WRONG_ANSWER
                db.commit()
        fixtures._objective_finish(data)
    else:
        fixtures._llm_complete(data)
    return data, finalization._finalize(data)


def _release(db, data, grade_id, *, actor_id=None):
    return release_persisted_grade(
        db, data.assignment_id, data.submission_id, grade_id,
        actor=db.get(User, actor_id or data.instructor_id),
    )


def _release_ids(db, data):
    return list(db.scalars(select(GradeRelease.id).where(
        GradeRelease.submission_id == data.submission_id,
    )))


def _assert_unreleased(db, data, status="SUBMITTED"):
    assert _release_ids(db, data) == []
    assert db.get(Submission, data.submission_id).status == status


def _reject(db, data, grade_id, reason, *, status="SUBMITTED"):
    with pytest.raises(GradeReleaseWorkflowError) as error:
        _release(db, data, grade_id)
    assert error.value.reason_code == reason
    with data.postgres.sessions() as reader:
        _assert_unreleased(reader, data, status)


@pytest.mark.parametrize(
    "kind,zero,percentage,counts",
    [
        ("objective", False, "100.00", (1, 0, 1)),
        ("objective", True, "0.00", (0, 1, 1)),
        ("llm", False, "80.00", None),
        ("combined", False, "68.00", (1, 1, 2)),
    ],
)
def test_committed_release_snapshot(postgres, kind, zero, percentage, counts):
    if kind == "combined":
        data, objective_id, llm_id, _ = finalization._prepare_combined(postgres)
        grade = finalization._finalize_combined(data, objective_id, llm_id)
        assert [(c["source"], Decimal(c["rubric_weight"]), Decimal(c["score_percentage"]))
                for c in grade.component_breakdown] == [
            ("OBJECTIVE", Decimal("40"), Decimal("50")),
            ("LLM", Decimal("60"), Decimal("80")),
        ]
    else:
        data, grade = _finalized(postgres, kind, zero=zero)

    with postgres.sessions() as db:
        _assert_unreleased(db, data)
        if kind == "objective":
            assignment = db.get(Assignment, data.assignment_id)
            advance_grading_configuration_version(assignment)
            assert assignment.grading_config_version > grade.configuration_version
            db.commit()
        before = db.scalar(text("SELECT transaction_timestamp()"))
        release_id = _release(db, data, grade.id).id
        after = db.scalar(text("SELECT clock_timestamp()"))
    expected_objective = None
    if counts is not None:
        passed, failed, total = counts
        expected_objective = {
            "passed_tests": passed, "failed_tests": failed, "total_tests": total,
            "summary": f"Automated tests: {passed} passed, {failed} failed out of {total}.",
        }
    with postgres.sessions() as reader:
        release = reader.get(GradeRelease, release_id)
        persisted_grade = reader.get(FinalGrade, grade.id)
        assert (release.assignment_id, release.submission_id, release.final_grade_id) == (
            data.assignment_id, data.submission_id, grade.id,
        )
        assert release.released_by_id == data.instructor_id
        assert before <= release.released_at <= after
        assert (persisted_grade.objective_run_id, persisted_grade.llm_run_id) == (
            grade.objective_run_id, grade.llm_run_id,
        )
        assert str(persisted_grade.final_percentage) == percentage
        assert release.feedback_snapshot == {
            "final_grade_id": str(grade.id),
            "policy_version": FEEDBACK_POLICY_VERSION,
            "final_percentage": percentage,
            "summary": f"Final grade: {percentage}%.",
            "objective_summary": expected_objective,
        }
        assert _release_ids(reader, data) == [release_id]
        assert reader.get(Submission, data.submission_id).status == "GRADED"


def test_missing_foreign_and_ineligible_grade(postgres):
    unfinalized = fixtures._create_fixture(postgres, "objective")
    data, grade = _finalized(postgres)
    with postgres.sessions() as db:
        _reject(db, unfinalized, uuid4(), "FINAL_GRADE_NOT_FOUND")
        _reject(db, unfinalized, grade.id, "FINAL_GRADE_NOT_FOUND")
        db.get(Submission, data.submission_id).status = "FAILED"
        db.commit()
        _reject(db, data, grade.id, "SUBMISSION_STATUS_INELIGIBLE", status="FAILED")


@pytest.mark.parametrize("kind", ["objective", "llm"])
def test_active_grading_blocks_release(postgres, kind):
    data, grade = _finalized(postgres, kind)
    model = ObjectiveGradingRun if kind == "objective" else LLMGradingRun
    with postgres.sessions() as db:
        original = db.get(model, data.run_id)
        fields = {col.key: getattr(original, col.key) for col in model.__table__.columns}
        fields.update(id=uuid4(), completed_at=None, started_at=None)
        if kind == "objective":
            fields.update(
                status=RunStatus.QUEUED, passed_tests=0, failed_tests=0,
                correctness_percentage=None,
            )
        else:
            fields.update(
                status="RUNNING", started_at=datetime.now(timezone.utc), claim_token=uuid4(),
                validated_criterion_count=0, llm_raw_score=None,
                llm_maximum_score=None, llm_percentage=None,
            )
        active = model(**fields)
        db.add(active)
        db.flush()
        _reject(db, data, grade.id, "ACTIVE_GRADING_WORK")
        # The service's rollback also discards the synthetic active row.
        assert db.get(model, fields["id"]) is None


def _review_context(db, data, grade):
    return {"final_grade": grade, "rubrics": {"LLM": db.get(Rubric, data.rubric_id)}}


@pytest.mark.parametrize("outcome", [
    HumanReviewOutcome.EVIDENCE_INSUFFICIENT, HumanReviewOutcome.INCONCLUSIVE,
])
def test_adverse_review_blocks_release(postgres, outcome):
    data, grade = _finalized(postgres, "llm")
    with postgres.sessions() as db:
        actor = db.get(User, data.instructor_id)
        case = reviews._add_case(db, _review_context(db, data, grade), actor, key_suffix=str(uuid4()))
        _reject(db, data, grade.id, "APPLICABLE_REVIEW_NOT_RESOLVED")
        reviews._resolve_case(db, case, actor, outcome)
        _reject(db, data, grade.id, "APPLICABLE_REVIEW_ADVERSE")


def test_sufficient_review_clears_only_its_case(postgres):
    data, grade = _finalized(postgres, "llm")
    with postgres.sessions() as db:
        actor = db.get(User, data.instructor_id)
        context = _review_context(db, data, grade)
        first = reviews._add_case(db, context, actor, key_suffix=str(uuid4()))
        second = reviews._add_case(db, context, actor, key_suffix=str(uuid4()))
        reviews._resolve_case(db, first, actor, HumanReviewOutcome.EVIDENCE_SUFFICIENT)
        _reject(db, data, grade.id, "APPLICABLE_REVIEW_NOT_RESOLVED")
        reviews._resolve_case(db, second, actor, HumanReviewOutcome.EVIDENCE_SUFFICIENT)
        release = _release(db, data, grade.id)
        audit = release.eligibility_snapshot["applicable_reviews"]
        assert {item["case_id"]: item["outcome"] for item in audit} == {
            str(first.id): "EVIDENCE_SUFFICIENT", str(second.id): "EVIDENCE_SUFFICIENT",
        }
        assert "PRIVATE_REVIEW_RATIONALE" not in str(audit)


@pytest.mark.parametrize("overlaps_retained_criteria", [True, False])
def test_review_criteria_must_belong_to_retained_evidence(postgres, overlaps_retained_criteria):
    data, grade = _finalized(postgres, "llm")
    criteria = [str(uuid4())]
    if overlaps_retained_criteria:
        criteria.append(str(data.rubric_id))
    with postgres.sessions() as db:
        actor = db.get(User, data.instructor_id)
        case = reviews._add_case(
            db, _review_context(db, data, grade), actor, key_suffix=str(uuid4()),
            required_criteria=criteria,
        )
        reviews._resolve_case(db, case, actor, HumanReviewOutcome.EVIDENCE_SUFFICIENT)
        _reject(db, data, grade.id, "REVIEW_APPLICABILITY_UNPROVABLE")


def _sql_rejected(connection, statement, params, sqlstate, constraint=None, *, column=None):
    with pytest.raises(DBAPIError) as error:
        with connection.begin_nested():
            connection.execute(text(statement), params)
    original = error.value.orig
    assert (getattr(original, "sqlstate", None) or original.pgcode) == sqlstate
    assert original.diag.constraint_name == constraint
    assert original.diag.column_name == column
    print(f"{sqlstate} {constraint or column or original.diag.message_primary}")


def test_database_constraints_and_immutable_rows(postgres):
    data, grade = _finalized(postgres)
    other, other_grade = _finalized(postgres)
    with postgres.sessions() as db:
        release = _release(db, data, grade.id)
    params = {
        "release": release.id, "grade": grade.id, "other_grade": other_grade.id,
        "other_assignment": other.assignment_id, "other_submission": other.submission_id,
    }
    with postgres.engine.connect() as connection:
        for statement in (
            "UPDATE grade_releases SET released_at = released_at WHERE id = :release",
            "DELETE FROM grade_releases WHERE id = :release",
            "UPDATE final_grades SET final_percentage = 0 WHERE id = :grade",
            "DELETE FROM final_grades WHERE id = :other_grade",
        ):
            _sql_rejected(connection, statement, params, "23514")

        def rejected_insert(final_id, assignment, submission, actor, state, constraint=None, *,
                            column=None, feedback="feedback_snapshot"):
            statement = f"""
                INSERT INTO grade_releases
                    (id, final_grade_id, assignment_id, submission_id, released_by_id,
                     release_policy_version, feedback_policy_version, feedback_snapshot,
                     request_fingerprint, eligibility_snapshot)
                SELECT :new_id, {final_id}, {assignment}, {submission}, {actor},
                       release_policy_version, feedback_policy_version, {feedback},
                       request_fingerprint, eligibility_snapshot
                FROM grade_releases WHERE id = :release
            """
            _sql_rejected(connection, statement, params | {"new_id": uuid4()}, state, constraint, column=column)

        # Decouple the two unique keys so each can be exercised independently.
        rejected_insert("final_grade_id", ":other_assignment", ":other_submission",
                        "released_by_id", "23505", "uq_grade_release_final_grade")
        rejected_insert(":other_grade", "assignment_id", "submission_id",
                        "released_by_id", "23505", "uq_grade_release_submission")
        rejected_insert(":new_id", ":other_assignment", ":other_submission",
                        "released_by_id", "23503", "fk_grade_release_final_grade_identity")
        rejected_insert(":other_grade", ":other_assignment", ":other_submission",
                        "NULL", "23502", column="released_by_id")
        rejected_insert(":other_grade", ":other_assignment", ":other_submission",
                        "released_by_id", "23502", column="feedback_snapshot", feedback="NULL")
    with postgres.sessions() as reader:
        assert _release_ids(reader, data) == [release.id]
        assert str(reader.get(FinalGrade, grade.id).final_percentage) == "100.00"
        assert reader.get(FinalGrade, other_grade.id) is not None


def test_idempotency_conflict_and_reauthorization(postgres):
    data, grade = _finalized(postgres)
    with postgres.sessions() as db:
        first_id = _release(db, data, grade.id).id
    with postgres.sessions() as db:
        submission = db.get(Submission, data.submission_id)
        assert submission.status == "GRADED"
        assert _release(db, data, grade.id).id == first_id
        with pytest.raises(HTTPException) as denied:
            _release(db, data, grade.id, actor_id=submission.student_id)
        assert denied.value.status_code == 403
        with pytest.raises(GradeReleaseWorkflowError) as conflict:
            _release(db, data, uuid4())
        assert conflict.value.reason_code == "GRADE_RELEASE_CONFLICT"
        assert _release_ids(db, data) == [first_id]


def test_rollback_after_flush_hides_uncommitted_release(postgres):
    data, grade = _finalized(postgres)
    observed = []

    def fail_after_flush(db, _flush_context):
        assert len(_release_ids(db, data)) == 1
        assert db.scalar(text("SELECT status FROM submissions WHERE id = :id"),
                         {"id": data.submission_id}) == "GRADED"
        with postgres.sessions() as reader:
            assert reader.scalar(text("SELECT pg_backend_pid()")) != db.scalar(text("SELECT pg_backend_pid()"))
            _assert_unreleased(reader, data)
        observed.append(True)
        db.execute(text("SELECT 1 / 0"))

    with postgres.sessions() as db:
        event.listen(db, "after_flush_postexec", fail_after_flush)
        try:
            _reject(db, data, grade.id, "GRADE_RELEASE_STORAGE_UNAVAILABLE")
        finally:
            event.remove(db, "after_flush_postexec", fail_after_flush)
        assert observed == [True]
        release_id = _release(db, data, grade.id).id
    with postgres.sessions() as reader:
        assert _release_ids(reader, data) == [release_id]
        assert reader.get(Submission, data.submission_id).status == "GRADED"


@pytest.mark.parametrize("kind", ["objective", "llm"])
def test_enqueue_before_and_after_finalization_and_release(postgres, kind):
    # These helpers enqueue through the services, then finish only the new run.
    data, grade = _finalized(postgres, kind)
    model = ObjectiveGradingRun if kind == "objective" else LLMGradingRun
    enqueue = enqueue_objective_grading if kind == "objective" else enqueue_llm_grading
    options = {} if kind == "objective" else {"settings": fixtures._settings()}
    with postgres.sessions() as db:
        assert db.get(model, data.run_id).status == "COMPLETED"
        for status in ("SUBMITTED", "GRADED"):
            assert db.get(Submission, data.submission_id).status == status
            message = "Finalized submissions cannot be graded again"
            if kind == "objective" and status == "GRADED":
                message = "cannot be regraded in its current state"
            with pytest.raises(GradingError, match=message) as error:
                enqueue(db, data.assignment_id, data.submission_id,
                        actor=db.get(User, data.instructor_id), **options)
            assert error.value.status_code == 409
            if status == "SUBMITTED":
                _release(db, data, grade.id)
        assert list(db.scalars(select(model.id).where(model.submission_id == data.submission_id))) == [data.run_id]
