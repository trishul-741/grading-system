"""Authenticated release and student retrieval on the migrated disposable PostgreSQL database."""

import json
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.auth.config import AuthSettings, get_auth_settings
from app.auth.security import hash_password
from app.database import get_db
from app.enums import TestVisibility as CaseVisibility, UserRole
from app.grading.config import ObjectiveGradingSettings, get_objective_grading_settings
from app.llm_grading.config import get_llm_grading_settings
from app.main import app
from app.models import Assignment, AssignmentTAMembership, FinalGrade, GradeRelease, Rubric, Submission, User
from app.models.llm_grading import LLMCriterionResult
from app.models.objective_grading import ObjectiveTestResult
from app.reliability.evidence_integration import assess_persisted_evidence
from app.reliability.human_review import HumanReviewOutcome
from app.services.grade_aggregation_service import calculate_persisted_grade_candidate
from app.services.grading_configuration import advance_grading_configuration_version

import test_final_grade_postgres as finalization
import test_grade_release_postgres as releases
import test_grade_release_service as reviews
import test_worker_completion_concurrency as fixtures
from test_grade_release_postgres import postgres


pytestmark = releases.pytestmark
NOT_FOUND = {"detail": "Released grade not found"}


@pytest.fixture(scope="module")
def api(postgres):
    roles = {
        "owner": UserRole.INSTRUCTOR, "other_instructor": UserRole.INSTRUCTOR,
        "student": UserRole.STUDENT, "other_student": UserRole.STUDENT,
        "admin": UserRole.ADMIN, "ta": UserRole.TA,
    }
    password = f"synthetic-test-password-{uuid4()}"
    password_hash = hash_password(password)
    with postgres.sessions() as db:
        users = {
            name: User(name=f"Synthetic Phase 13D.3 {name}",
                       email=f"phase13d3-{uuid4().hex}@example.test",
                       password_hash=password_hash, role=role)
            for name, role in roles.items()
        }
        db.add_all(users.values())
        db.commit()
        ids = {name: user.id for name, user in users.items()}
        emails = {name: user.email for name, user in users.items()}

    def override_db():
        with postgres.sessions() as db:
            yield db

    settings = AuthSettings(secret_key=f"phase13d3-test-only-{uuid4().hex}")
    previous = app.dependency_overrides.copy()
    app.dependency_overrides.update({
        get_db: override_db,
        get_auth_settings: lambda: settings,
        get_objective_grading_settings: lambda: ObjectiveGradingSettings(
            api_enabled=True, environment="development",
        ),
        get_llm_grading_settings: fixtures._settings,
    })
    try:
        with TestClient(app) as client:
            headers = {}
            for name, email in emails.items():
                response = client.post("/auth/login", json={"email": email, "password": password})
                assert response.status_code == 200
                headers[name] = {"Authorization": f"Bearer {response.json()['access_token']}"}
                assert client.get("/auth/me", headers=headers[name]).json()["id"] == str(ids[name])
            probe = client.post("/auth/login", json={"email": emails["owner"], "password": password})
            assert probe.status_code == 200
            headers["revocation_probe"] = {"Authorization": f"Bearer {probe.json()['access_token']}"}
            yield client, headers, ids
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def _path(data):
    return f"/assignments/{data.assignment_id}/submissions/{data.submission_id}"


def _actors(ids):
    return ids["owner"], ids["student"]


def _release_http(client, path, headers, grade_id):
    return client.post(f"{path}/final-grade/release", headers=headers, json={"final_grade_id": str(grade_id)})


def _expect(response, status, body):
    assert response.status_code == status, response.text
    assert response.json() == body


def _assert_staff_release(response, data, grade_id, actor_id):
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {
        "id", "assignment_id", "submission_id", "final_grade_id", "released_by_id",
        "released_at", "release_policy_version", "feedback_policy_version",
    }
    assert (body["assignment_id"], body["submission_id"], body["final_grade_id"], body["released_by_id"]) == (
        str(data.assignment_id), str(data.submission_id), str(grade_id), str(actor_id),
    )
    assert response.headers["Cache-Control"] == "no-store"
    return body


def test_staff_release_http_permissions_validation_and_retry(postgres, api):
    client, headers, ids = api
    data, grade = releases._finalized(postgres, actor_ids=_actors(ids))
    other, other_grade = releases._finalized(postgres, actor_ids=_actors(ids))
    path = _path(data)
    with postgres.sessions() as db:
        db.add(AssignmentTAMembership(
            assignment_id=data.assignment_id, ta_id=ids["ta"], granted_by=ids["owner"],
        ))
        db.commit()

    denied = {
        "ta": (403, "Instructor permission is required"),
        "student": (403, "Instructor permission is required"),
        "other_instructor": (404, "Assignment not found"),
    }
    unauthenticated = _release_http(client, path, {}, grade.id)
    _expect(unauthenticated, 401, {"detail": "Valid authentication is required"})
    assert unauthenticated.headers["WWW-Authenticate"] == "Bearer"
    for role, (status, detail) in denied.items():
        _expect(_release_http(client, path, headers[role], grade.id), status, {"detail": detail})

    cross = f"/assignments/{other.assignment_id}/submissions/{data.submission_id}"
    for request_path, requested_grade in ((cross, grade.id), (path, uuid4()), (path, other_grade.id)):
        _expect(_release_http(client, request_path, headers["owner"], requested_grade),
                404, {"detail": "Final grade not found"})

    url = f"{path}/final-grade/release"
    missing = client.post(url, headers=headers["owner"], json={})
    assert missing.status_code == 422
    assert missing.json()["detail"][0]["loc"] == ["body", "final_grade_id"]
    overrides = {
        "final_percentage": 99, "feedback_snapshot": "SYNTHETIC_UNAPPROVED_FEEDBACK",
        "released_by_id": str(ids["admin"]), "released_at": "2026-01-01T00:00:00Z",
        "eligibility_snapshot": {"eligible": True},
    }
    rejected = client.post(url, headers=headers["owner"], json={"final_grade_id": str(grade.id), **overrides})
    assert rejected.status_code == 422
    assert {tuple(err["loc"]) for err in rejected.json()["detail"]} == {
        ("body", field) for field in overrides
    }
    assert "SYNTHETIC_UNAPPROVED_FEEDBACK" not in rejected.text
    with postgres.sessions() as db:
        releases._assert_unreleased(db, data)

    first = _assert_staff_release(_release_http(client, path, headers["owner"], grade.id),
                                  data, grade.id, ids["owner"])
    _expect(_release_http(client, path, headers["owner"], grade.id), 200, first)
    for role, (status, detail) in denied.items():
        _expect(_release_http(client, path, headers[role], grade.id), status, {"detail": detail})
    _expect(_release_http(client, path, headers["owner"], other_grade.id),
            409, {"detail": "A different release already exists for this submission"})
    _assert_staff_release(_release_http(client, _path(other), headers["admin"], other_grade.id),
                          other, other_grade.id, ids["admin"])
    with postgres.sessions() as db:
        assert [str(key) for key in releases._release_ids(db, data)] == [first["id"]]
        assert db.get(Submission, data.submission_id).status == "GRADED"
        assert db.get(Submission, other.submission_id).status == "GRADED"
    _expect(_release_http(client, path, headers["revocation_probe"], grade.id), 200, first)
    assert client.post("/auth/logout", headers=headers["revocation_probe"]).status_code == 204
    _expect(_release_http(client, path, headers["revocation_probe"], grade.id),
            401, {"detail": "Valid authentication is required"})


def _student_body(data, percentage, counts):
    summary = None
    if counts is not None:
        passed, failed, total = counts
        summary = {
            "passed_tests": passed, "failed_tests": failed, "total_tests": total,
            "summary": f"Automated tests: {passed} passed, {failed} failed out of {total}.",
        }
    return {
        "assignment_id": str(data.assignment_id), "submission_id": str(data.submission_id),
        "final_percentage": percentage, "feedback": f"Final grade: {percentage}%.",
        "objective_summary": summary,
    }


def _assert_student(response, data, percentage, counts):
    _expect(response, 200, _student_body(data, percentage, counts))
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("kind,zero,percentage,counts", [
    ("objective", False, "100.00", (1, 0, 1)),
    ("objective", True, "0.00", (0, 1, 1)),
    ("llm", False, "80.00", None),
])
def test_student_readback_and_historical_configuration(postgres, api, kind, zero, percentage, counts):
    client, headers, ids = api
    data, grade = releases._finalized(postgres, kind, zero=zero, actor_ids=_actors(ids))
    path = _path(data)
    url = f"{path}/released-grade"
    _expect(client.get(url, headers=headers["student"]), 404, NOT_FOUND)
    assert _release_http(client, path, headers["owner"], grade.id).status_code == 200
    _assert_student(client.get(url, headers=headers["student"]), data, percentage, counts)
    with postgres.sessions() as db:
        advance_grading_configuration_version(db.get(Assignment, data.assignment_id))
        db.commit()
    _assert_student(client.get(url, headers=headers["student"]), data, percentage, counts)


def test_student_uniform_404_and_invalid_snapshot(postgres, api):
    client, headers, ids = api
    unreleased, _ = releases._finalized(postgres, actor_ids=_actors(ids))
    graded_only, invalid_grade = releases._finalized(postgres, actor_ids=_actors(ids))
    released, grade = releases._finalized(postgres, actor_ids=_actors(ids))
    assert _release_http(client, _path(released), headers["owner"], grade.id).status_code == 200
    with postgres.sessions() as db:
        db.get(Submission, graded_only.submission_id).status = "GRADED"
        db.commit()
    cross = f"/assignments/{unreleased.assignment_id}/submissions/{released.submission_id}/released-grade"
    missing = f"/assignments/{unreleased.assignment_id}/submissions/{uuid4()}/released-grade"
    cases = [
        (f"{_path(unreleased)}/released-grade", "student"),
        (f"{_path(graded_only)}/released-grade", "student"),
        (f"{_path(released)}/released-grade", "other_student"),
        (cross, "student"),
        (missing, "student"),
    ]
    for url, role in cases:
        _expect(client.get(url, headers=headers[role]), 404, NOT_FOUND)

    # Insert a new test-owned row with valid relational identity and a bad snapshot.
    with postgres.sessions() as db:
        db.add(GradeRelease(
            assignment_id=graded_only.assignment_id, submission_id=graded_only.submission_id,
            final_grade_id=invalid_grade.id, released_by_id=ids["owner"],
            release_policy_version="synthetic", feedback_policy_version=releases.FEEDBACK_POLICY_VERSION,
            request_fingerprint="a" * 64, eligibility_snapshot={},
            feedback_snapshot={
                "final_grade_id": str(invalid_grade.id), "policy_version": releases.FEEDBACK_POLICY_VERSION,
                "final_percentage": "100.00", "objective_summary": _student_body(
                    graded_only, "100.00", (1, 0, 1),
                )["objective_summary"],
                "summary": "SYNTHETIC_PRIVATE_INVALID_FEEDBACK",
            },
        ))
        db.commit()
    _expect(client.get(f"{_path(graded_only)}/released-grade", headers=headers["student"]), 404, NOT_FOUND)
    released_url = f"{_path(released)}/released-grade"
    assert client.get(released_url).status_code == 401
    for role in ("owner", "admin", "ta", "other_instructor"):
        _expect(client.get(released_url, headers=headers[role]), 403, {"detail": "Student access is required"})


def _stored_state(postgres, data):
    with postgres.sessions() as db:
        return db.execute(text("""
            SELECT to_jsonb(s), to_jsonb(f), to_jsonb(r)
            FROM submissions s JOIN final_grades f ON f.submission_id = s.id
            JOIN grade_releases r ON r.final_grade_id = f.id
            WHERE s.id = :submission_id
        """), {"submission_id": data.submission_id}).one()


def test_combined_workflow_and_student_disclosure(postgres, api):
    client, headers, ids = api
    data, objective_id, llm_id, approval_id = finalization._prepare_combined(
        postgres, actor_ids=_actors(ids), hidden_test=True,
    )
    path = _path(data)
    student_url = f"{path}/released-grade"
    with postgres.sessions() as db:
        hidden = db.scalar(select(ObjectiveTestResult).where(
            ObjectiveTestResult.grading_run_id == objective_id,
            ObjectiveTestResult.visibility == CaseVisibility.HIDDEN,
        ))
        hidden_id = str(hidden.test_case_id_snapshot)
        hidden.stderr = "SYNTHETIC_PRIVATE_COMPILER_OUTPUT"
        hidden.actual_output = "SYNTHETIC_PRIVATE_EXECUTION_OUTPUT"
        llm = db.scalar(select(LLMCriterionResult).where(LLMCriterionResult.run_id == llm_id))
        llm.explanation = "SYNTHETIC_PRIVATE_LLM_EXPLANATION"
        llm.suggestions = ["SYNTHETIC_PRIVATE_LLM_SUGGESTION"]
        evidence_excerpt = llm.evidence[0]["excerpt"]
        llm_criterion = llm.criterion_id_snapshot
        db.commit()
        evidence = assess_persisted_evidence(
            db, submission_id=data.submission_id, required_sources=("OBJECTIVE", "LLM"),
            required_criteria=(llm_criterion,), objective_run_id=objective_id, llm_run_id=llm_id,
        )
        assert evidence.decision.outcome.value == "SUFFICIENT_EVIDENCE"
        candidate = calculate_persisted_grade_candidate(
            db, data.assignment_id, data.submission_id, objective_run_id=objective_id,
            llm_run_id=llm_id, actor=db.get(User, ids["owner"]),
        )
        assert str(candidate.candidate.percentage) == "68.00"
        with pytest.raises(HTTPException) as denied:
            calculate_persisted_grade_candidate(
                db, data.assignment_id, data.submission_id, objective_run_id=objective_id,
                llm_run_id=llm_id, actor=db.get(User, ids["student"]),
            )
        assert denied.value.status_code == 403

    selected = {"objective_run_id": str(objective_id), "llm_run_id": str(llm_id)}
    response = client.post(f"{path}/final-grade/", headers=headers["owner"], json=selected)
    assert response.status_code == 200, response.text
    grade = response.json()
    assert grade["final_percentage"] == "68.00"
    assert [(part["source"], Decimal(part["rubric_weight"]), Decimal(part["score_percentage"]))
            for part in grade["component_breakdown"]] == [
        ("OBJECTIVE", Decimal(40), Decimal(50)), ("LLM", Decimal(60), Decimal(80)),
    ]
    assert grade["finalized_by_id"] == str(ids["owner"])
    _expect(client.get(student_url, headers=headers["student"]), 404, NOT_FOUND)

    with postgres.sessions() as db:
        finalized = db.get(FinalGrade, UUID(grade["id"]))
        actor = db.get(User, ids["owner"])
        context = {"final_grade": finalized, "rubrics": {"LLM": db.get(Rubric, llm_criterion)}}
        case = reviews._add_case(db, context, actor, key_suffix=str(uuid4()))
        review = reviews._resolve_case(db, case, actor, HumanReviewOutcome.EVIDENCE_SUFFICIENT)
        case_id, review_id = str(case.id), str(review.id)
    release = _assert_staff_release(_release_http(client, path, headers["owner"], grade["id"]),
                                    data, grade["id"], ids["owner"])
    before_reads = _stored_state(postgres, data)
    assert before_reads[0]["status"] == "GRADED"
    for _ in range(2):
        student = client.get(student_url, headers=headers["student"])
        _assert_student(student, data, "68.00", (1, 1, 2))
    assert _stored_state(postgres, data) == before_reads
    _expect(client.get(student_url, headers=headers["other_student"]), 404, NOT_FOUND)
    _expect(_release_http(client, path, headers["owner"], grade["id"]), 200, release)
    for source in ("objective", "llm"):
        assert client.post(f"{path}/grade/{source}", headers=headers["owner"], json={}).status_code == 409

    objective = client.get(f"{path}/grading-runs/{objective_id}", headers=headers["student"])
    assert objective.status_code == 200
    assert client.get(f"{path}/grading-runs/latest", headers=headers["student"]).json() == objective.json()
    assert {key: objective.json()[key] for key in (
        "id", "status", "total_tests", "passed_tests", "failed_tests", "correctness_percentage", "results",
    )} == {
        "id": str(objective_id), "status": "COMPLETED", "total_tests": 2, "passed_tests": 1,
        "failed_tests": 1, "correctness_percentage": 50.0, "results": [],
    }
    submission = client.get(path, headers=headers["student"])
    assert submission.status_code == 200
    assert submission.json()["status"] == "GRADED"
    assert set(submission.json()) == {
        "id", "assignment_id", "student_id", "submission_number", "source_code",
        "language", "status", "submitted_at",
    }
    cases = f"/assignments/{data.assignment_id}/escalation-cases"
    denied_responses = [
        client.get(f"{path}/llm-grading-runs/latest", headers=headers["student"]),
        client.get(f"{path}/llm-grading-runs/{llm_id}", headers=headers["student"]),
        client.get(f"{path}/final-grade/", headers=headers["student"]),
        client.post(f"{path}/final-grade/", headers=headers["student"], json=selected),
        _release_http(client, path, headers["student"], grade["id"]),
        client.get(f"/assignments/{data.assignment_id}/grade-aggregation-approvals/", headers=headers["student"]),
        client.get(cases, headers=headers["student"]),
        client.get(f"{cases}/{case_id}", headers=headers["student"]),
        client.get(f"{cases}/{case_id}/audit", headers=headers["student"]),
    ]
    for denied in denied_responses:
        assert denied.status_code == 403, denied.text
        assert set(denied.json()) == {"detail"}
    assert client.get(f"{cases}/{case_id}", headers=headers["owner"]).status_code == 200

    disclosure = json.dumps([student.json(), submission.json(), objective.json(),
                             *[response.json() for response in denied_responses]])
    for marker in (
        "SYNTHETIC_PRIVATE", "PRIVATE_REVIEW_RATIONALE", "EVIDENCE_SUFFICIENT",
        str(llm_id), str(llm_criterion), hidden_id, grade["id"], release["id"],
        case_id, review_id, str(approval_id), grade["configuration_sha256"],
        grade["request_fingerprint"], str(ids["owner"]),
    ):
        assert marker not in disclosure
    assert str(objective_id) not in student.text
    assert evidence_excerpt and evidence_excerpt not in student.text
