"""Synthetic independent human annotations; never call an external model."""

from decimal import Decimal
import hashlib
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.grading.errors import GradingError
from app.models import AssignmentTAMembership, HumanEvaluation, GradingExperiment, ExperimentSubmission
from app.schemas.human_evaluation import HumanEvaluationCreate
from app.services.human_evaluation_service import get_annotation_context, record_human_evaluation


@pytest.fixture
def annotation_records(db_session, objective_records, users):
    rubric = [{
        "criterion_id": str(uuid4()), "name": "Structure", "description": "Use coherent functions.",
        "max_marks": "10.00", "weight": "60.00", "evaluation_type": "LLM",
    }, {
        "criterion_id": str(uuid4()), "name": "Readability", "description": "Use clear names.",
        "max_marks": "5.00", "weight": "40.00", "evaluation_type": "LLM",
    }]
    source = objective_records.submission.source_code
    experiment = GradingExperiment(
        assignment_id=objective_records.assignment.id, name="Human reference fixture",
        description="Synthetic annotation tests", hypothesis="Human grades may vary.",
        created_by=users["instructor"].id, provider="openai_compatible", model="mock-only-model",
        prompt_version="llm-rubric-v1", generation_config={}, repetitions=5, status="DRAFT",
        rubric_snapshot=rubric, rubric_sha256=hashlib.sha256(json.dumps(
            rubric, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode()).hexdigest(),
        assignment_snapshot={"description": "Evaluate the fixture", "language": "CPP"},
        analysis_config={},
    )
    entry = ExperimentSubmission(
        submission_id=objective_records.submission.id, position=1,
        source_snapshot=source, source_sha256=hashlib.sha256(source.encode()).hexdigest(),
    )
    experiment.entries = [entry]
    db_session.add(experiment)
    db_session.add(AssignmentTAMembership(
        assignment_id=objective_records.assignment.id, ta_id=users["ta"].id,
        granted_by=users["instructor"].id,
    ))
    db_session.commit()
    return SimpleNamespace(experiment=experiment, entry=entry, rubric=rubric, records=objective_records)


def prefix(records):
    return f"/assignments/{records.experiment.assignment_id}/experiments/{records.experiment.id}/submissions/{records.entry.submission_id}"


def payload(records, **overrides):
    return {"criteria": [
        {"criterion_id": records.rubric[0]["criterion_id"], "awarded_marks": 8, "rationale": "Coherent structure."},
        {"criterion_id": records.rubric[1]["criterion_id"], "awarded_marks": 3.5, "rationale": "Naming could improve."},
    ], "rationale": "Independent synthetic reference grade.", **overrides}


def test_valid_human_annotation_uses_trusted_maxima(client, annotation_records, db_session, users):
    response = client.post(prefix(annotation_records) + "/human-evaluations", json=payload(annotation_records))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["evaluator_id"] == str(users["instructor"].id)
    assert body["version"] == 1 and body["status"] == "SUBMITTED"
    assert {item["max_marks"] for item in body["results"]} == {"10.00", "5.00"}
    assert len(db_session.scalars(select(HumanEvaluation)).all()) == 1
    assert body["source_sha256"] == annotation_records.entry.source_sha256
    assert body["rubric_sha256"] == annotation_records.experiment.rubric_sha256


def test_context_is_frozen_and_has_no_model_or_human_marks(client, annotation_records, db_session):
    original = annotation_records.entry.source_snapshot
    annotation_records.records.submission.source_code = "changed live source"
    db_session.commit()
    client.post(prefix(annotation_records) + "/human-evaluations", json=payload(annotation_records))
    response = client.get(prefix(annotation_records) + "/annotation-context")
    assert response.status_code == 200
    body = response.json()
    assert body["source_code"] == original
    assert "awarded_marks" not in response.text and "llm_raw_score" not in response.text
    assert "results" not in body and "evaluations" not in body
    assert "changed live source" not in response.text


def test_multiple_independent_human_evaluators_are_preserved(client, annotation_records, token_for, db_session):
    route = prefix(annotation_records) + "/human-evaluations"
    first = client.post(route, json=payload(annotation_records))
    second_payload = payload(annotation_records)
    second_payload["criteria"][0]["awarded_marks"] = 6
    second = client.post(route, json=second_payload, headers={"Authorization": "Bearer " + token_for("ta")})
    assert first.status_code == second.status_code == 201
    assert first.json()["evaluator_id"] != second.json()["evaluator_id"]
    stored = db_session.scalars(select(HumanEvaluation)).all()
    assert len(stored) == 2 and {item.version for item in stored} == {1}
    assert len(client.get(route).json()) == 2


def test_corrections_require_explicit_latest_parent_and_preserve_history(client, annotation_records, db_session):
    route = prefix(annotation_records) + "/human-evaluations"
    first = client.post(route, json=payload(annotation_records)).json()
    assert client.post(route, json=payload(annotation_records)).status_code == 409
    revised = payload(annotation_records, supersedes_id=first["id"])
    revised["criteria"][0]["awarded_marks"] = 9
    second = client.post(route, json=revised)
    assert second.status_code == 201, second.text
    assert second.json()["version"] == 2 and second.json()["supersedes_id"] == first["id"]
    assert client.post(route, json=revised).status_code == 409
    rows = db_session.scalars(select(HumanEvaluation).order_by(HumanEvaluation.version)).all()
    assert len(rows) == 2 and rows[0].results[0].awarded_marks in {Decimal("8"), Decimal("3.5")}
    assert {item.awarded_marks for item in rows[0].results} == {Decimal("8"), Decimal("3.5")}


def test_orm_annotation_records_cannot_be_overwritten(client, annotation_records, db_session):
    client.post(prefix(annotation_records) + "/human-evaluations", json=payload(annotation_records))
    annotation = db_session.scalars(select(HumanEvaluation)).one()
    annotation.rationale = "overwrite attempt"
    with pytest.raises(ValueError, match="immutable"):
        db_session.commit()
    db_session.rollback()
    annotation = db_session.scalars(select(HumanEvaluation)).one()
    annotation.results[0].awarded_marks = 0
    with pytest.raises(ValueError, match="immutable"):
        db_session.commit()
    db_session.rollback()
    assert annotation.rationale == "Independent synthetic reference grade."


def _two_annotations(client, annotation_records, token_for):
    route = prefix(annotation_records) + "/human-evaluations"
    first = client.post(route, json=payload(annotation_records)).json()
    second = client.post(route, json=payload(annotation_records),
                         headers={"Authorization": "Bearer " + token_for("ta")}).json()
    return first, second


def test_adjudication_is_a_new_record_with_explicit_provenance(client, annotation_records, token_for, db_session):
    first, second = _two_annotations(client, annotation_records, token_for)
    response = client.post(prefix(annotation_records) + "/human-evaluations", json=payload(
        annotation_records, status="ADJUDICATED", adjudicates_ids=[first["id"], second["id"]],
    ), headers={"Authorization": "Bearer " + token_for("admin")})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "ADJUDICATED" and set(body["adjudicates_ids"]) == {first["id"], second["id"]}
    assert len(db_session.scalars(select(HumanEvaluation)).all()) == 3


def test_ta_cannot_adjudicate(client, annotation_records, token_for):
    first, second = _two_annotations(client, annotation_records, token_for)
    response = client.post(prefix(annotation_records) + "/human-evaluations", json=payload(
        annotation_records, status="ADJUDICATED", supersedes_id=second["id"],
        adjudicates_ids=[first["id"], second["id"]],
    ), headers={"Authorization": "Bearer " + token_for("ta")})
    assert response.status_code == 403


def test_adjudication_corrections_cannot_revert_to_submitted(client, annotation_records, token_for):
    first, second = _two_annotations(client, annotation_records, token_for)
    route = prefix(annotation_records) + "/human-evaluations"
    headers = {"Authorization": "Bearer " + token_for("admin")}
    adjudication = client.post(route, json=payload(
        annotation_records, status="ADJUDICATED", adjudicates_ids=[first["id"], second["id"]],
    ), headers=headers).json()
    rejected = client.post(route, json=payload(
        annotation_records, supersedes_id=adjudication["id"], status="SUBMITTED",
    ), headers=headers)
    assert rejected.status_code == 409 and "remain adjudicated" in rejected.text
    corrected = client.post(route, json=payload(
        annotation_records, supersedes_id=adjudication["id"], status="ADJUDICATED",
        adjudicates_ids=[first["id"], second["id"]],
    ), headers=headers)
    assert corrected.status_code == 201 and corrected.json()["version"] == 2


@pytest.mark.parametrize("which", ["missing", "duplicate", "same_evaluator", "unknown"])
def test_adjudication_requires_compatible_independent_human_references(client, annotation_records, token_for, which):
    first, second = _two_annotations(client, annotation_records, token_for)
    identities = [first["id"], second["id"]]
    if which == "missing":
        identities = identities[:1]
    elif which == "duplicate":
        identities = [first["id"], first["id"]]
    elif which == "same_evaluator":
        latest = client.post(prefix(annotation_records) + "/human-evaluations", json=payload(
            annotation_records, supersedes_id=first["id"],
        )).json()
        identities = [first["id"], latest["id"]]
    else:
        identities = [first["id"], str(uuid4())]
    response = client.post(prefix(annotation_records) + "/human-evaluations", json=payload(
        annotation_records, status="ADJUDICATED", adjudicates_ids=identities,
    ), headers={"Authorization": "Bearer " + token_for("admin")})
    assert response.status_code == 422, response.text


def test_adjudication_rejects_a_superseded_reference(client, annotation_records, token_for):
    first, second = _two_annotations(client, annotation_records, token_for)
    assert client.post(prefix(annotation_records) + "/human-evaluations", json=payload(
        annotation_records, supersedes_id=first["id"],
    )).status_code == 201
    response = client.post(prefix(annotation_records) + "/human-evaluations", json=payload(
        annotation_records, status="ADJUDICATED", adjudicates_ids=[first["id"], second["id"]],
    ), headers={"Authorization": "Bearer " + token_for("admin")})
    assert response.status_code == 409


@pytest.mark.parametrize("role,expected", [
    ("instructor", 200), ("admin", 200), ("ta", 200), ("student", 403),
    ("other_student", 403), ("other_instructor", 404), ("other_ta", 404),
])
def test_human_annotation_roles_are_checked_at_api(client, annotation_records, token_for, role, expected):
    headers = {"Authorization": "Bearer " + token_for(role)}
    base = prefix(annotation_records)
    assert client.get(base + "/annotation-context", headers=headers).status_code == expected
    assert client.get(base + "/human-evaluations", headers=headers).status_code == expected
    response = client.post(base + "/human-evaluations", json=payload(annotation_records), headers=headers)
    assert response.status_code == (201 if expected == 200 else expected)


def test_direct_service_calls_still_restrict_students(db_session, annotation_records, users):
    experiment = annotation_records.experiment
    with pytest.raises(GradingError) as denied:
        get_annotation_context(db_session, experiment.assignment_id, experiment.id,
                               annotation_records.entry.submission_id, actor=users["student"])
    assert denied.value.status_code == 403
    with pytest.raises(GradingError) as denied:
        record_human_evaluation(db_session, experiment.assignment_id, experiment.id,
                                annotation_records.entry.submission_id,
                                HumanEvaluationCreate.model_validate(payload(annotation_records)), actor=users["student"])
    assert denied.value.status_code == 403


@pytest.mark.parametrize("change", ["negative", "too_high", "missing", "duplicate", "unknown", "max_override", "evaluator_override", "model_override"])
def test_invalid_human_marks_or_impersonation_are_rejected(client, annotation_records, db_session, change):
    body = payload(annotation_records)
    if change == "negative":
        body["criteria"][0]["awarded_marks"] = -1
    elif change == "too_high":
        body["criteria"][0]["awarded_marks"] = 11
    elif change == "missing":
        body["criteria"].pop()
    elif change == "duplicate":
        body["criteria"][1]["criterion_id"] = body["criteria"][0]["criterion_id"]
    elif change == "unknown":
        body["criteria"][0]["criterion_id"] = str(uuid4())
    elif change == "max_override":
        body["criteria"][0]["max_marks"] = 100
    elif change == "evaluator_override":
        body["evaluator_id"] = str(uuid4())
    else:
        body["model"] = "pretend-human-reference"
    response = client.post(prefix(annotation_records) + "/human-evaluations", json=body)
    assert response.status_code == 422, response.text
    assert not db_session.scalars(select(HumanEvaluation)).all()


def test_human_context_scope_and_authentication(client, annotation_records):
    base = prefix(annotation_records)
    assert client.get(base.replace(str(annotation_records.experiment.id), str(uuid4())) + "/annotation-context").status_code == 404
    assert client.get(base.replace(str(annotation_records.entry.submission_id), str(uuid4())) + "/annotation-context").status_code == 404
    client.headers.pop("Authorization", None)
    assert client.get(base + "/annotation-context").status_code == 401
    assert client.post(base + "/human-evaluations", json=payload(annotation_records)).status_code == 401


def test_human_persistence_errors_are_sanitized(client, annotation_records, db_session, monkeypatch):
    def unavailable():
        raise SQLAlchemyError("private-provider-key-or-database-password")
    monkeypatch.setattr(db_session, "commit", unavailable)
    response = client.post(prefix(annotation_records) + "/human-evaluations", json=payload(annotation_records))
    assert response.status_code == 503 and "private-provider-key" not in response.text
