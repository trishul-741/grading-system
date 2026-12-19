"""Phase 11C live-review tests use synthetic grading data and isolated SQLite."""

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.enums import EvaluationType
from app.grading.errors import GradingError
from app.models import (
    AssignmentTAMembership,
    EscalationAuditEvent,
    EscalationCase,
    EscalationReviewEvent,
    EscalationReviewSubmission,
    LLMCriterionResult,
    LLMGradingRun,
    Rubric,
)
from app.reliability.human_review import (
    REVIEW_DECISION_CONTRACT_VERSION,
    HumanReviewOutcome,
    ReviewState,
    derive_review_state,
)
from app.services.escalation_service import create_escalation_case
from app.services.escalation_review_service import (
    assign_escalation_reviewer,
    resolve_escalation_review,
    start_escalation_review,
    submit_escalation_review,
)


@pytest.fixture
def review_settings():
    from app.llm_grading.config import LLMGradingSettings

    return LLMGradingSettings(
        provider="openai_compatible",
        model="synthetic-phase11c",
        api_key="synthetic-test-only-key",
        retry_base_seconds=0,
    )


def _create_review_case(db_session, objective_records, users, review_settings):
    from app.services.llm_grading_service import enqueue_llm_grading

    rubric = Rubric(
        assignment_id=objective_records.assignment.id,
        criterion="Synthetic explanation",
        description="Use a clear method.",
        max_marks=Decimal("5.00"),
        weight=Decimal("100.00"),
        evaluation_type=EvaluationType.LLM,
    )
    db_session.add(rubric)
    db_session.commit()
    run = enqueue_llm_grading(
        db_session,
        objective_records.assignment.id,
        objective_records.submission.id,
        actor=users["instructor"],
        settings=review_settings,
    )
    run.status = "COMPLETED"
    run.completed_at = datetime.now(timezone.utc)
    run.validated_criterion_count = 1
    run.llm_raw_score = Decimal("3.00")
    run.llm_maximum_score = Decimal("5.00")
    run.llm_percentage = Decimal("60.0000")
    run.results = [LLMCriterionResult(
        criterion_id_snapshot=rubric.id,
        position=1,
        name=rubric.criterion,
        description=rubric.description,
        max_marks=Decimal("5.00"),
        awarded_marks=Decimal("3.00"),
        explanation="Synthetic test-only explanation.",
        evidence=[{
            "kind": "DIRECT",
            "line_start": 1,
            "line_end": 1,
            "excerpt": "synthetic excerpt",
            "description": "synthetic fixture only",
        }],
        suggestions=[],
        evidence_sufficient=False,
    )]
    db_session.commit()
    case = create_escalation_case(
        db_session,
        objective_records.assignment.id,
        objective_records.submission.id,
        required_sources=("LLM",),
        required_criteria=(rubric.id,),
        llm_run_id=run.id,
        actor=users["instructor"],
    )
    return SimpleNamespace(case=case, rubric=rubric, run=run)


@pytest.fixture
def review_case(db_session, objective_records, users, review_settings):
    return _create_review_case(db_session, objective_records, users, review_settings)


def _api_url(review_case, assignment_id=None):
    assignment_id = assignment_id or review_case.case.assignment_id
    return f"/assignments/{assignment_id}/escalation-cases/{review_case.case.id}"


def test_full_authorized_review_lifecycle_is_append_only_and_does_not_grade(
    db_session, client, token_for, users, objective_records, review_case,
):
    case = review_case.case
    initial_submission_status = objective_records.submission.status
    initial_case_status = case.status

    assigned = client.post(
        f"{_api_url(review_case)}/assignment",
        json={"reviewer_id": str(users["instructor"].id)},
    )
    assert assigned.status_code == 200
    assert assigned.json()["review_state"] == ReviewState.ASSIGNED.value
    assert assigned.json()["assigned_reviewer_id"] == str(users["instructor"].id)

    started = client.post(f"{_api_url(review_case)}/start")
    assert started.status_code == 200
    assert started.json()["review_state"] == ReviewState.IN_REVIEW.value

    submitted = client.post(
        f"{_api_url(review_case)}/review",
        json={
            "outcome": HumanReviewOutcome.EVIDENCE_SUFFICIENT.value,
            "rationale": "The required criterion has sufficient direct evidence.",
        },
    )
    assert submitted.status_code == 200
    assert submitted.json()["review_state"] == ReviewState.REVIEW_SUBMITTED.value
    assert submitted.json()["review_submission"]["outcome"] == "EVIDENCE_SUFFICIENT"
    assert submitted.json()["review_submission"]["decision_contract_version"] == REVIEW_DECISION_CONTRACT_VERSION

    client.headers["Authorization"] = "Bearer " + token_for("admin")
    resolved = client.post(f"{_api_url(review_case)}/resolve")
    assert resolved.status_code == 200
    assert resolved.json()["review_state"] == ReviewState.RESOLVED.value
    assert resolved.json()["status"] == initial_case_status == "OPEN"

    history = client.get(f"{_api_url(review_case)}/audit")
    assert history.status_code == 200
    assert [entry["event_type"] for entry in history.json()] == [
        "CASE_CREATED", "ASSIGNED", "IN_REVIEW", "REVIEW_SUBMITTED", "RESOLVED",
    ]
    assert history.json()[3]["outcome"] == "EVIDENCE_SUFFICIENT"
    assert db_session.scalar(
        select(func.count()).select_from(EscalationReviewEvent)
        .where(EscalationReviewEvent.case_id == case.id)
    ) == 4
    assert db_session.scalar(
        select(func.count()).select_from(EscalationReviewSubmission)
        .where(EscalationReviewSubmission.case_id == case.id)
    ) == 1
    assert db_session.scalar(
        select(func.count()).select_from(EscalationAuditEvent)
        .where(EscalationAuditEvent.escalation_case_id == case.id)
    ) == 1
    db_session.refresh(case)
    db_session.refresh(objective_records.submission)
    assert case.status == initial_case_status
    assert objective_records.submission.status == initial_submission_status
    assert not hasattr(case, "final_grade")
    assert not hasattr(objective_records.submission, "final_grade")

    serialized = repr(resolved.json()) + repr(history.json())
    assert "objective-private-source" not in serialized
    assert "synthetic test-only explanation" not in serialized


def test_authorized_read_scope_and_instructor_admin_only_actions(
    db_session, client, token_for, users, review_case,
):
    assignment_id = review_case.case.assignment_id
    db_session.add(AssignmentTAMembership(
        assignment_id=assignment_id,
        ta_id=users["ta"].id,
    ))
    db_session.commit()
    path = _api_url(review_case)
    listed = client.get(
        f"/assignments/{assignment_id}/escalation-cases",
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    client.headers["Authorization"] = "Bearer " + token_for("student")
    assert client.get(path).status_code == 403

    client.headers["Authorization"] = "Bearer " + token_for("other_instructor")
    assert client.get(path).status_code == 404

    client.headers["Authorization"] = "Bearer " + token_for("ta")
    assert client.get(path).status_code == 200
    assert client.post(
        f"{path}/assignment",
        json={"reviewer_id": str(users["instructor"].id)},
    ).status_code == 403

    client.headers["Authorization"] = "Bearer " + token_for("instructor")
    response = client.post(
        f"{path}/assignment",
        json={"reviewer_id": str(users["ta"].id)},
    )
    assert response.status_code == 403

    client.headers["Authorization"] = "Bearer " + token_for("instructor")
    assert client.post(
        f"{path}/assignment",
        json={"reviewer_id": str(users["other_instructor"].id)},
    ).status_code == 404


def test_assigned_reviewer_is_required_for_start_and_submission(
    db_session, users, objective_records, review_case,
):
    case = review_case.case
    path = objective_records.assignment.id

    with pytest.raises(GradingError) as error:
        start_escalation_review(db_session, path, case.id, actor=users["instructor"])
    assert error.value.status_code == 409

    assign_escalation_reviewer(
        db_session, path, case.id, users["instructor"].id, actor=users["instructor"],
    )
    with pytest.raises(GradingError) as error:
        start_escalation_review(db_session, path, case.id, actor=users["admin"])
    assert error.value.status_code == 403

    start_escalation_review(db_session, path, case.id, actor=users["instructor"])
    with pytest.raises(GradingError) as error:
        submit_escalation_review(
            db_session,
            path,
            case.id,
            outcome=HumanReviewOutcome.INCONCLUSIVE,
            rationale="Synthetic rationale.",
            actor=users["admin"],
        )
    assert error.value.status_code == 403


def test_invalid_transitions_and_duplicate_assignment_fail_closed(
    db_session, users, objective_records, review_case,
):
    case = review_case.case
    assignment_id = objective_records.assignment.id
    with pytest.raises(GradingError) as error:
        resolve_escalation_review(db_session, assignment_id, case.id, actor=users["instructor"])
    assert error.value.status_code == 409

    assign_escalation_reviewer(
        db_session, assignment_id, case.id, users["instructor"].id, actor=users["instructor"],
    )
    with pytest.raises(GradingError) as error:
        assign_escalation_reviewer(
            db_session, assignment_id, case.id, users["admin"].id, actor=users["instructor"],
        )
    assert error.value.status_code == 409
    with pytest.raises(GradingError) as error:
        submit_escalation_review(
            db_session,
            assignment_id,
            case.id,
            outcome="UNSUPPORTED",
            rationale="Synthetic rationale.",
            actor=users["instructor"],
        )
    assert error.value.status_code == 422


def test_freshness_is_reassessed_before_every_transition(
    db_session, users, objective_records, review_case,
):
    case = review_case.case
    review_case.rubric.description = "Changed synthetic rubric."
    db_session.commit()

    with pytest.raises(GradingError) as error:
        assign_escalation_reviewer(
            db_session,
            objective_records.assignment.id,
            case.id,
            users["instructor"].id,
            actor=users["instructor"],
        )
    assert error.value.status_code == 409
    assert "stale or incompatible" in error.value.detail
    assert db_session.scalar(
        select(func.count()).select_from(EscalationReviewEvent)
        .where(EscalationReviewEvent.case_id == case.id)
    ) == 0


def test_review_submission_and_audit_insert_roll_back_together(
    db_session, users, objective_records, review_case, monkeypatch,
):
    case = review_case.case
    assignment_id = objective_records.assignment.id
    assign_escalation_reviewer(
        db_session, assignment_id, case.id, users["instructor"].id, actor=users["instructor"],
    )
    start_escalation_review(
        db_session, assignment_id, case.id, actor=users["instructor"],
    )

    def fail_commit():
        raise IntegrityError("synthetic commit failure", {}, RuntimeError("expected"))

    monkeypatch.setattr(db_session, "commit", fail_commit)
    with pytest.raises(GradingError) as error:
        submit_escalation_review(
            db_session,
            assignment_id,
            case.id,
            outcome=HumanReviewOutcome.EVIDENCE_INSUFFICIENT,
            rationale="Synthetic rollback test.",
            actor=users["instructor"],
        )
    assert error.value.status_code == 409
    assert db_session.scalar(
        select(func.count()).select_from(EscalationReviewSubmission)
        .where(EscalationReviewSubmission.case_id == case.id)
    ) == 0
    assert db_session.scalar(
        select(func.count()).select_from(EscalationReviewEvent)
        .where(
            EscalationReviewEvent.case_id == case.id,
            EscalationReviewEvent.event_type == "REVIEW_SUBMITTED",
        )
    ) == 0


def test_database_constraints_prevent_duplicate_workflow_events(
    db_session, users, objective_records, review_case,
):
    case = review_case.case
    assignment_id = objective_records.assignment.id
    assign_escalation_reviewer(
        db_session, assignment_id, case.id, users["instructor"].id, actor=users["instructor"],
    )
    duplicate = EscalationReviewEvent(
        case_id=case.id,
        sequence=1,
        event_type="ASSIGNED",
        actor_id=users["instructor"].id,
        reviewer_id=users["instructor"].id,
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    assert db_session.scalar(
        select(func.count()).select_from(EscalationReviewEvent)
        .where(EscalationReviewEvent.case_id == case.id)
    ) == 1


def test_live_review_history_and_original_case_are_immutable(
    db_session, users, objective_records, review_case,
):
    case = review_case.case
    assignment_id = objective_records.assignment.id
    assign_escalation_reviewer(
        db_session, assignment_id, case.id, users["instructor"].id, actor=users["instructor"],
    )
    start_escalation_review(
        db_session, assignment_id, case.id, actor=users["instructor"],
    )
    submit_escalation_review(
        db_session,
        assignment_id,
        case.id,
        outcome=HumanReviewOutcome.EVIDENCE_INSUFFICIENT,
        rationale="Synthetic immutable review record.",
        actor=users["instructor"],
    )
    workflow_event = db_session.scalar(
        select(EscalationReviewEvent)
        .where(
            EscalationReviewEvent.case_id == case.id,
            EscalationReviewEvent.event_type == "ASSIGNED",
        )
    )
    workflow_event.event_type = "RESOLVED"
    with pytest.raises(ValueError, match="immutable"):
        db_session.flush()
    db_session.rollback()

    review = db_session.scalar(
        select(EscalationReviewSubmission)
        .where(EscalationReviewSubmission.case_id == case.id)
    )
    review.rationale = "Attempted mutation."
    with pytest.raises(ValueError, match="immutable"):
        db_session.flush()
    db_session.rollback()

    with pytest.raises(ValueError, match="immutable"):
        case.status = "RESOLVED"
        db_session.flush()
    db_session.rollback()


def test_workflow_derivation_rejects_malformed_and_nonsequential_history():
    reviewer_id = uuid4()
    actor_id = reviewer_id
    events = [
        SimpleNamespace(
            sequence=1,
            event_type="ASSIGNED",
            actor_id=actor_id,
            reviewer_id=reviewer_id,
            review_submission_id=None,
        ),
        SimpleNamespace(
            sequence=2,
            event_type="IN_REVIEW",
            actor_id=actor_id,
            reviewer_id=reviewer_id,
            review_submission_id=None,
        ),
    ]
    assert derive_review_state(events).state == ReviewState.IN_REVIEW
    events[1].sequence = 3
    with pytest.raises(ValueError, match="sequence"):
        derive_review_state(events)


def test_api_requires_authentication_and_rejects_unapproved_outcomes(
    raw_client, client, token_for, review_case,
):
    path = _api_url(review_case)
    raw_client.headers.pop("Authorization", None)
    assert raw_client.get(path).status_code == 401
    client.headers["Authorization"] = "Bearer " + token_for("instructor")
    response = client.post(
        f"{path}/review",
        json={"outcome": "FINAL_GRADE", "rationale": "Synthetic rationale."},
    )
    assert response.status_code == 422
    response = client.post(
        f"{path}/review",
        json={"outcome": "EVIDENCE_SUFFICIENT", "rationale": "   "},
    )
    assert response.status_code == 422


def test_request_cannot_supply_actor_identity(client, users, review_case):
    response = client.post(
        f"{_api_url(review_case)}/assignment",
        json={
            "reviewer_id": str(users["instructor"].id),
            "actor_id": str(users["admin"].id),
        },
    )
    assert response.status_code == 422
