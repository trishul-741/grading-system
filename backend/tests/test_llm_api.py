"""Authenticated API/database tests; no provider request or paid call is made."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.enums import EvaluationType, ProgrammingLanguage
from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings, get_llm_grading_settings
from app.models import Assignment, AssignmentTAMembership, LLMGradingRun, Rubric, Submission
from app.services.llm_grading_service import enqueue_llm_grading, get_llm_grading_run


@pytest.fixture
def llm_settings():
    return LLMGradingSettings(provider="openai_compatible", model="test-configured-model",
                              api_key="test-secret-never-expose", retry_base_seconds=0)


@pytest.fixture
def llm_api(client, llm_settings):
    from app.main import app
    app.dependency_overrides[get_llm_grading_settings] = lambda: llm_settings
    return client


@pytest.fixture
def llm_records(db_session, objective_records):
    db_session.add_all([
        Rubric(assignment_id=objective_records.assignment.id, criterion="Structure",
               description="Prefer meaningful helper functions", max_marks=Decimal("10"),
               weight=Decimal("30"), evaluation_type=EvaluationType.LLM),
        Rubric(assignment_id=objective_records.assignment.id, criterion="Readability",
               description="Use clear names", max_marks=Decimal("5"),
               weight=Decimal("20"), evaluation_type=EvaluationType.LLM),
        Rubric(assignment_id=objective_records.assignment.id, criterion="Correctness",
               max_marks=Decimal("20"), weight=Decimal("50"), evaluation_type=EvaluationType.TEST),
    ])
    db_session.commit()
    return objective_records


def prefix(records):
    return f"/assignments/{records.assignment.id}/submissions/{records.submission.id}"


def test_enqueue_only_snapshots_llm_criteria_without_execution(llm_api, llm_records, db_session, monkeypatch):
    from app.execution.service import ExecutionService
    def forbidden(*args, **kwargs):
        raise AssertionError("Enqueue must not execute code")
    monkeypatch.setattr(ExecutionService, "execute", forbidden)
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={})
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "QUEUED" and body["llm_raw_score"] is None
    assert body["validated_criterion_count"] == 0 and body["results"] == []
    assert "test-secret-never-expose" not in response.text
    assert llm_records.submission.source_code not in response.text
    run = db_session.scalars(select(LLMGradingRun)).one()
    assert {item["name"] for item in run.rubric_snapshot} == {"Readability", "Structure"}
    assert run.source_sha256 == hashlib.sha256(llm_records.submission.source_code.encode()).hexdigest()
    assert db_session.get(Submission, llm_records.submission.id).status == "SUBMITTED"
    assert llm_api.get(prefix(llm_records) + "/llm-grading-runs/" + body["id"]).json() == body
    assert llm_api.get(prefix(llm_records) + "/llm-grading-runs/latest").json() == body


@pytest.mark.parametrize("body", [
    {"provider": "student-choice"}, {"model": "student-model"}, {"rubric": []},
    {"max_marks": 1000}, {"awarded_marks": 10}, {"source_code": "new source"},
])
def test_caller_cannot_override_grading_inputs(llm_api, llm_records, body):
    assert llm_api.post(prefix(llm_records) + "/grade/llm", json=body).status_code == 422


def test_duplicate_request_conflicts(llm_api, llm_records, db_session):
    route = prefix(llm_records) + "/grade/llm"
    assert llm_api.post(route, json={}).status_code == 202
    assert llm_api.post(route, json={}).status_code == 409
    assert len(db_session.scalars(select(LLMGradingRun)).all()) == 1


def test_http_429_retry_history_is_exposed_and_completed_request_is_idempotent(
    llm_api, llm_records, db_session, llm_settings, monkeypatch,
):
    from io import BytesIO
    import json
    from urllib.error import HTTPError
    from app.models.llm_grading import LLMProviderQuota
    from test_llm_provider import envelope, transport
    from test_llm_worker import worker_for

    base = prefix(llm_records)
    queued = llm_api.post(base + "/grade/llm", json={}).json()
    run_id = UUID(queued["id"])
    error = HTTPError("https://private.example", 429, "private-provider-body",
                      {"Retry-After": "120", "x-request-id": "rate-limited-request",
                       "x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "2m"},
                      BytesIO(b"private-provider-body"))
    transport(monkeypatch, error=error)
    assert worker_for(db_session, llm_settings, None).run_once()
    response = llm_api.get(base + "/llm-grading-runs/" + queued["id"])
    pending = response.json()
    assert pending["status"] == "QUEUED" and pending["failure_kind"] == "PROVIDER"
    assert pending["attempts"][0]["http_status"] == 429
    assert pending["quota_snapshot"]["remaining_tokens"] == 0
    assert pending["next_attempt_at"] and pending["retry_deadline_at"]
    assert pending["llm_percentage"] is None
    assert "private-provider-body" not in response.text
    assert llm_settings.api_key.get_secret_value() not in response.text

    run = db_session.get(LLMGradingRun, run_id)
    run.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    quota = db_session.scalar(select(LLMProviderQuota))
    quota.blocked_until = run.next_attempt_at
    db_session.commit()
    criteria = [{"criterion_id": item["criterion_id"], "awarded_marks": float(item["max_marks"]),
                 "max_marks": float(item["max_marks"]), "explanation": "The source satisfies this criterion.",
                 "evidence": [{"kind": "DIRECT", "line_start": 1, "line_end": 1,
                               "excerpt": "int main()", "description": "The source declares main."}],
                 "suggestions": [], "evidence_sufficient": True} for item in run.rubric_snapshot]
    transport(monkeypatch, envelope(json.dumps({"criteria": criteria})))
    assert worker_for(db_session, llm_settings, None).run_once()
    completed = llm_api.get(base + "/llm-grading-runs/" + queued["id"]).json()
    assert completed["status"] == "COMPLETED" and completed["attempt_count"] == 2
    assert completed["attempts"][0] == pending["attempts"][0]
    assert completed["attempts"][1]["outcome"] == "VALIDATED"
    assert completed["token_usage"]["total_tokens"] == 20
    assert llm_api.post(base + "/grade/llm", json={}).json()["id"] == queued["id"]


def test_database_index_prevents_concurrent_active_runs(llm_api, llm_records, db_session):
    assert llm_api.post(prefix(llm_records) + "/grade/llm", json={}).status_code == 202
    first = db_session.scalars(select(LLMGradingRun)).one()
    values = {column.name: getattr(first, column.name) for column in LLMGradingRun.__table__.columns if column.name != "id"}
    db_session.add(LLMGradingRun(**values))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.parametrize("role,expected", [
    ("instructor", 202), ("admin", 202), ("ta", 202), ("other_ta", 404),
    ("other_instructor", 404), ("student", 403), ("other_student", 403),
])
def test_enqueue_assignment_roles(llm_api, llm_records, db_session, users, token_for, role, expected):
    db_session.add(AssignmentTAMembership(assignment_id=llm_records.assignment.id,
                   ta_id=users["ta"].id, granted_by=users["instructor"].id))
    db_session.commit()
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={},
                            headers={"Authorization": "Bearer " + token_for(role)})
    assert response.status_code == expected, response.text


@pytest.mark.parametrize("role,expected", [
    ("instructor", 200), ("admin", 200), ("ta", 200), ("other_ta", 404),
    ("other_instructor", 404), ("student", 403), ("other_student", 403),
])
def test_detailed_evidence_is_staff_only(llm_api, llm_records, db_session, users, token_for, role, expected):
    queued = llm_api.post(prefix(llm_records) + "/grade/llm", json={}).json()
    db_session.add(AssignmentTAMembership(assignment_id=llm_records.assignment.id,
                   ta_id=users["ta"].id, granted_by=users["instructor"].id))
    db_session.commit()
    headers = {"Authorization": "Bearer " + token_for(role)}
    for suffix in ("/llm-grading-runs/latest", "/llm-grading-runs/" + queued["id"]):
        response = llm_api.get(prefix(llm_records) + suffix, headers=headers)
        assert response.status_code == expected, response.text


def test_services_enforce_access_without_router(db_session, llm_records, users, llm_settings):
    with pytest.raises(GradingError) as error:
        enqueue_llm_grading(db_session, llm_records.assignment.id, llm_records.submission.id,
                            actor=users["student"], settings=llm_settings)
    assert error.value.status_code == 403
    run = enqueue_llm_grading(db_session, llm_records.assignment.id, llm_records.submission.id,
                              actor=users["instructor"], settings=llm_settings)
    with pytest.raises(GradingError) as error:
        get_llm_grading_run(db_session, run.assignment_id, run.submission_id, run.id, actor=users["student"])
    assert error.value.status_code == 403


@pytest.mark.parametrize("method,suffix", [("post", "/grade/llm"), ("get", "/llm-grading-runs/latest")])
def test_authentication_required(llm_api, llm_records, method, suffix):
    llm_api.headers.pop("Authorization", None)
    assert getattr(llm_api, method)(prefix(llm_records) + suffix).status_code == 401


@pytest.mark.parametrize("evaluation_type,error", [(EvaluationType.TEST, "no applicable"), (EvaluationType.HYBRID, "HYBRID")])
def test_non_llm_configuration_rejected(llm_api, llm_records, db_session, evaluation_type, error):
    for item in db_session.scalars(select(Rubric)).all():
        item.evaluation_type = evaluation_type
    db_session.commit()
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={})
    assert response.status_code == 422 and error in response.json()["detail"]
    assert db_session.scalars(select(LLMGradingRun)).all() == []


@pytest.mark.parametrize("field,value", [("max_marks", 0), ("max_marks", -1), ("weight", 0), ("weight", 101), ("criterion", "  "), ("description", "a" * 16001)])
def test_invalid_database_rubric_configuration(llm_api, llm_records, db_session, field, value):
    criterion = db_session.scalars(select(Rubric).where(Rubric.evaluation_type == EvaluationType.LLM)).first()
    setattr(criterion, field, value)
    db_session.commit()
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={})
    assert response.status_code == 422, response.text


def test_snapshots_survive_rubric_assignment_source_edits(llm_api, llm_records, db_session):
    queued = llm_api.post(prefix(llm_records) + "/grade/llm", json={}).json()
    run = db_session.scalars(select(LLMGradingRun)).one()
    snapshot = [dict(item) for item in run.rubric_snapshot]
    assignment_snapshot = dict(run.assignment_snapshot)
    source_hash = run.source_sha256
    for item in db_session.scalars(select(Rubric)).all():
        item.max_marks = 1
        item.description = "Changed after enqueue"
    llm_records.submission.source_code = "int main() { return 1; }"
    llm_records.assignment.description = "Changed after enqueue"
    db_session.commit()
    db_session.refresh(run)
    assert run.rubric_snapshot == snapshot and run.assignment_snapshot == assignment_snapshot
    assert run.source_sha256 == source_hash
    assert llm_api.get(prefix(llm_records) + "/llm-grading-runs/" + queued["id"]).status_code == 200


def test_history_and_retry_do_not_overwrite_existing_run(llm_api, llm_records, db_session):
    base = prefix(llm_records)
    first = llm_api.post(base + "/grade/llm", json={}).json()
    previous = db_session.scalars(select(LLMGradingRun)).one()
    previous.status = "FAILED"
    previous.error_category = "PROVIDER_TIMEOUT"
    previous.error_message = "The provider request timed out."
    previous.completed_at = datetime.now(timezone.utc)
    db_session.commit()
    second = llm_api.post(base + "/grade/llm", json={})
    assert second.status_code == 202
    assert second.json()["id"] != first["id"]
    assert llm_api.get(base + "/llm-grading-runs/latest").json()["id"] == second.json()["id"]
    historical = llm_api.get(base + "/llm-grading-runs/" + first["id"]).json()
    assert historical["status"] == "FAILED" and historical["error_category"] == "PROVIDER_TIMEOUT"
    assert len(db_session.scalars(select(LLMGradingRun)).all()) == 2


def test_missing_provider_is_safe_configuration_error(llm_api, llm_records, db_session):
    from app.main import app
    app.dependency_overrides[get_llm_grading_settings] = lambda: LLMGradingSettings(provider=None, model=None, api_key=None)
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={})
    assert response.status_code == 503 and "configured" in response.text
    assert db_session.scalars(select(LLMGradingRun)).all() == []


def test_history_remains_readable_without_provider_configuration(llm_api, llm_records):
    from app.main import app
    queued = llm_api.post(prefix(llm_records) + "/grade/llm", json={}).json()
    def must_not_read_configuration():
        raise AssertionError("Historical reads do not require provider configuration")
    app.dependency_overrides[get_llm_grading_settings] = must_not_read_configuration
    assert llm_api.get(prefix(llm_records) + "/llm-grading-runs/" + queued["id"]).status_code == 200


def test_database_failure_does_not_create_zero_marks(llm_api, llm_records, db_session, monkeypatch):
    def fail_commit():
        raise SQLAlchemyError("private-database-credentials")
    monkeypatch.setattr(db_session, "commit", fail_commit)
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={})
    assert response.status_code == 503 and "private-database-credentials" not in response.text
    assert db_session.scalars(select(LLMGradingRun)).all() == []


def test_target_assignment_only_and_no_reference_or_test_inputs(llm_api, llm_records, db_session):
    llm_records.add_test("private-test-input", "private-test-expected")
    other = Assignment(created_by=llm_records.assignment.created_by, title="Other", description="Private other assignment", language=ProgrammingLanguage.CPP)
    db_session.add(other)
    db_session.flush()
    db_session.add(Rubric(assignment_id=other.id, criterion="Other rubric secret", max_marks=5, weight=10, evaluation_type=EvaluationType.LLM))
    db_session.commit()
    assert llm_api.post(prefix(llm_records) + "/grade/llm", json={}).status_code == 202
    run = db_session.scalars(select(LLMGradingRun)).one()
    assert "Other rubric secret" not in str(run.rubric_snapshot)
    assert "private-test-input" not in str(run.assignment_snapshot)
    assert "private-test-expected" not in str(run.rubric_snapshot)
    response = llm_api.get(f"/assignments/{other.id}/submissions/{llm_records.submission.id}/llm-grading-runs/{run.id}")
    assert response.status_code == 404


def test_missing_run_is_404(llm_api, llm_records):
    base = prefix(llm_records)
    assert llm_api.get(base + "/llm-grading-runs/latest").status_code == 404
    assert llm_api.get(base + "/llm-grading-runs/" + str(uuid4())).status_code == 404


def test_service_sanitizes_malformed_environment_after_authorization(db_session, llm_records, users, monkeypatch):
    monkeypatch.setenv("LLM_GRADING_TIMEOUT_SECONDS", "private-invalid-configuration-value")
    get_llm_grading_settings.cache_clear()
    try:
        # Staff authorization is checked before looking at provider configuration.
        with pytest.raises(GradingError) as denied:
            enqueue_llm_grading(db_session, llm_records.assignment.id, llm_records.submission.id,
                                actor=users["student"])
        assert denied.value.status_code == 403
        with pytest.raises(GradingError) as unavailable:
            enqueue_llm_grading(db_session, llm_records.assignment.id, llm_records.submission.id,
                                actor=users["instructor"])
        assert unavailable.value.status_code == 503
        assert "private-invalid" not in str(unavailable.value)
        assert db_session.scalars(select(LLMGradingRun)).all() == []
    finally:
        get_llm_grading_settings.cache_clear()


@pytest.mark.parametrize("source", ["", " \n\t", "\x00", "a" * 65537],
                         ids=["empty", "whitespace", "nul", "oversized"])
def test_invalid_or_excessive_submission_is_not_enqueued(llm_api, llm_records, db_session, source):
    llm_records.submission.source_code = source
    db_session.commit()
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={})
    assert response.status_code == 422
    assert db_session.scalars(select(LLMGradingRun)).all() == []


def test_empty_rubric_and_mixed_hybrid_configuration_are_rejected(llm_api, llm_records, db_session):
    criteria = db_session.scalars(select(Rubric)).all()
    hybrid = next(item for item in criteria if item.evaluation_type == EvaluationType.TEST)
    hybrid.evaluation_type = EvaluationType.HYBRID
    db_session.commit()
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={})
    assert response.status_code == 422 and "HYBRID" in response.text
    for criterion in criteria:
        db_session.delete(criterion)
    db_session.commit()
    response = llm_api.post(prefix(llm_records) + "/grade/llm", json={})
    assert response.status_code == 422 and "no applicable" in response.text


def test_source_language_mismatch_is_rejected(llm_api, llm_records, db_session):
    llm_records.submission.language = ProgrammingLanguage.PYTHON
    db_session.commit()
    assert llm_api.post(prefix(llm_records) + "/grade/llm", json={}).status_code == 422
