"""Phase 13B release tests using isolated SQLite fixtures only."""

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, update
from sqlalchemy.exc import IntegrityError

from app.enums import (
    EvaluationType,
    TestVisibility as CaseVisibility,
)
from app.grading.enums import RunStatus, TestOutcome as ObjectiveOutcome
from app.models.escalation import EscalationCase
from app.models.escalation_review import (
    EscalationReviewEvent,
    EscalationReviewSubmission,
)
from app.models.final_grade import FinalGrade
from app.models.grade_release import GradeRelease
from app.models.llm_grading import LLMGradingRun, LLMCriterionResult
from app.models.objective_grading import ObjectiveGradingRun, ObjectiveTestResult
from app.models.rubric import Rubric
from app.models.submission import Submission
from app.grading.errors import GradingError
from app.reliability.evidence import DECISION_CONTRACT_VERSION, EvidenceSource
from app.reliability.escalation import ESCALATION_CONTRACT_VERSION
from app.reliability.human_review import (
    HumanReviewOutcome,
    REVIEW_DECISION_CONTRACT_VERSION,
)
from app.schemas.grade_aggregation import (
    CriterionSourceMappingInput,
    GradeAggregationApprovalCreate,
)
from app.services.final_grade_service import finalize_persisted_grade
from app.services.grade_aggregation_service import approve_grade_aggregation_configuration
from app.services import grade_release_service
from app.services.grade_release_service import (
    GradeReleaseWorkflowError,
    release_persisted_grade,
)
from app.services.llm_grading_service import enqueue_llm_grading
from app.services.objective_grading_service import enqueue_objective_grading
from app.services.student_grade_service import get_student_released_grade


def _prepared_grade(db_session, records, actor, sources, *, objective_passed=True):
    source_set = set(sources)
    weights = Decimal("100") if len(source_set) == 1 else Decimal("50")
    rubrics = {}
    test_cases = []
    if "OBJECTIVE" in source_set:
        test_cases = [
            records.add_test("1\n", "1\n", visibility=CaseVisibility.PUBLIC),
            records.add_test("2\n", "2\n", visibility=CaseVisibility.HIDDEN),
        ]
        rubric = Rubric(
            assignment_id=records.assignment.id,
            criterion="Objective correctness",
            description="Passes the objective tests",
            max_marks=Decimal("10.00"),
            weight=weights,
            evaluation_type=EvaluationType.TEST,
        )
        db_session.add(rubric)
        rubrics["OBJECTIVE"] = rubric
    if "LLM" in source_set:
        rubric = Rubric(
            assignment_id=records.assignment.id,
            criterion="Code quality",
            description="Uses clear and maintainable code",
            max_marks=Decimal("10.00"),
            weight=weights,
            evaluation_type=EvaluationType.LLM,
        )
        db_session.add(rubric)
        rubrics["LLM"] = rubric
    db_session.commit()

    mappings = []
    for source, rubric in rubrics.items():
        mappings.append(CriterionSourceMappingInput(
            criterion_id=rubric.id,
            source=EvidenceSource(source),
            objective_test_ids=(
                tuple(case.id for case in test_cases)
                if source == "OBJECTIVE"
                else ()
            ),
            semantic_scope_ids=(f"scope-{source.lower()}",),
            semantic_scope_statement=f"Distinct scope for {source.lower()} evidence",
        ))
    approval = approve_grade_aggregation_configuration(
        db_session,
        records.assignment.id,
        GradeAggregationApprovalCreate(
            mappings=tuple(mappings),
            semantic_non_overlap_confirmed=True,
        ),
        actor=actor,
    )

    objective_run = None
    if "OBJECTIVE" in source_set:
        passed = len(test_cases) if objective_passed else 0
        objective_run = ObjectiveGradingRun(
            assignment_id=records.assignment.id,
            submission_id=records.submission.id,
            status=RunStatus.COMPLETED,
            total_tests=len(test_cases),
            passed_tests=passed,
            failed_tests=len(test_cases) - passed,
            correctness_percentage=(
                Decimal(passed) / Decimal(len(test_cases)) * Decimal("100")
            ).quantize(Decimal("0.001")),
            queued_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            engine_version="objective-test-v1",
            comparison_policy_version="text-v1",
            execution_engine_version="cpp-test-v1",
            configuration_version=approval.configuration_version,
            source_sha256=hashlib.sha256(records.submission.source_code.encode()).hexdigest(),
            language=records.submission.language.value,
            previous_submission_status="SUBMITTED",
            execution_settings={},
        )
        objective_run.results = [
            ObjectiveTestResult(
                test_case_id=case.id,
                test_case_id_snapshot=case.id,
                position=index,
                visibility=case.visibility,
                input_data=case.input,
                expected_output=case.expected_output,
                outcome=(
                    ObjectiveOutcome.PASSED if index <= passed else ObjectiveOutcome.WRONG_ANSWER
                ),
            )
            for index, case in enumerate(test_cases, start=1)
        ]
        db_session.add(objective_run)

    llm_run = None
    if "LLM" in source_set:
        rubric = rubrics["LLM"]
        rubric_snapshot = [{
            "criterion_id": str(rubric.id),
            "name": rubric.criterion,
            "description": rubric.description,
            "max_marks": "10.00",
            "weight": format(weights, ".2f"),
            "evaluation_type": "LLM",
        }]
        rubric_sha256 = hashlib.sha256(json.dumps(
            rubric_snapshot,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()).hexdigest()
        llm_run = LLMGradingRun(
            assignment_id=records.assignment.id,
            submission_id=records.submission.id,
            status="COMPLETED",
            provider="test-provider",
            model="test-model",
            prompt_version="test-prompt-v1",
            rubric_snapshot=rubric_snapshot,
            rubric_sha256=rubric_sha256,
            assignment_snapshot={
                "description": records.assignment.description,
                "constraints": records.assignment.constraints,
                "language": records.submission.language.value,
                "input_format": records.assignment.input_format,
                "output_format": records.assignment.output_format,
            },
            source_sha256=hashlib.sha256(records.submission.source_code.encode()).hexdigest(),
            configuration_version=approval.configuration_version,
            language=records.submission.language.value,
            queued_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            validated_criterion_count=1,
            llm_raw_score=Decimal("10.00"),
            llm_maximum_score=Decimal("10.00"),
            llm_percentage=Decimal("100.0000"),
            adversarial_indicators=[],
            attempt_count=1,
        )
        llm_run.results = [LLMCriterionResult(
            criterion_id_snapshot=rubric.id,
            position=1,
            name=rubric.criterion,
            description=rubric.description,
            max_marks=Decimal("10.00"),
            awarded_marks=Decimal("10.00"),
            explanation="Synthetic private explanation.",
            evidence=[{"kind": "INTERPRETATION", "description": "Synthetic evidence."}],
            suggestions=["Synthetic private suggestion."],
            evidence_sufficient=True,
        )]
        db_session.add(llm_run)

    db_session.commit()
    final_grade = finalize_persisted_grade(
        db_session,
        records.assignment.id,
        records.submission.id,
        objective_run_id=objective_run.id if objective_run else None,
        llm_run_id=llm_run.id if llm_run else None,
        actor=actor,
    )
    return {
        "assignment": records.assignment,
        "submission": records.submission,
        "rubrics": rubrics,
        "objective_run": objective_run,
        "llm_run": llm_run,
        "final_grade": final_grade,
    }


def test_release_receipt_can_be_read_after_reload_and_is_manager_scoped(client, token_for, db_session, objective_records, users):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ["OBJECTIVE"])
    path = f"/assignments/{objective_records.assignment.id}/submissions/{objective_records.submission.id}/final-grade/release"
    assert client.get(path).status_code == 404
    published = client.post(path, json={"final_grade_id": str(context["final_grade"].id)})
    assert published.status_code == 200, published.text
    receipt = client.get(path)
    assert receipt.status_code == 200
    assert receipt.json()["id"] == published.json()["id"]
    assert receipt.headers["cache-control"] == "no-store"
    assert db_session.query(GradeRelease).count() == 1
    client.headers["Authorization"] = "Bearer " + token_for(users["student"])
    assert client.get(path).status_code == 403


def _add_case(db_session, grade_context, actor, *, key_suffix="one", **overrides):
    grade = grade_context["final_grade"]
    rubric = grade_context["rubrics"]["LLM"]
    fields = dict(
        id=uuid4(),
        assignment_id=grade.assignment_id,
        submission_id=grade.submission_id,
        selected_objective_run_id=None,
        selected_llm_run_id=grade.llm_run_id,
        required_sources=["LLM"],
        required_criteria=[str(rubric.id)],
        evidence_outcome="INSUFFICIENT_EVIDENCE",
        recommendation="HUMAN_REVIEW_CANDIDATE",
        reason_codes=[
            "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT",
            "LLM_CRITERION_EVIDENCE_INSUFFICIENT",
        ],
        evidence_contract_version=DECISION_CONTRACT_VERSION,
        recommendation_contract_version=ESCALATION_CONTRACT_VERSION,
        idempotency_key=hashlib.sha256(key_suffix.encode()).hexdigest(),
        created_by=actor.id,
    )
    case = EscalationCase(**(fields | overrides))
    db_session.add(case)
    db_session.commit()
    return case


def _resolve_case(db_session, case, actor, outcome):
    reviewer_id = actor.id
    review = EscalationReviewSubmission(
        id=uuid4(),
        case_id=case.id,
        reviewer_id=reviewer_id,
        selected_objective_run_id=case.selected_objective_run_id,
        selected_llm_run_id=case.selected_llm_run_id,
        criterion_ids=case.required_criteria,
        outcome=outcome.value,
        rationale="PRIVATE_REVIEW_RATIONALE_DO_NOT_DISCLOSE",
        decision_contract_version=REVIEW_DECISION_CONTRACT_VERSION,
    )
    db_session.add(review)
    db_session.flush()
    for sequence, event_type in enumerate(
        ("ASSIGNED", "IN_REVIEW", "REVIEW_SUBMITTED", "RESOLVED"),
        start=1,
    ):
        db_session.add(EscalationReviewEvent(
            id=uuid4(),
            case_id=case.id,
            sequence=sequence,
            event_type=event_type,
            actor_id=reviewer_id,
            reviewer_id=reviewer_id,
            review_submission_id=review.id if event_type == "REVIEW_SUBMITTED" else None,
        ))
    db_session.commit()
    return review


def _advance_case(db_session, case, actor, state):
    event_types = {
        "ASSIGNED": ("ASSIGNED",),
        "IN_REVIEW": ("ASSIGNED", "IN_REVIEW"),
        "REVIEW_SUBMITTED": ("ASSIGNED", "IN_REVIEW", "REVIEW_SUBMITTED"),
    }[state]
    review_id = None
    if state == "REVIEW_SUBMITTED":
        review = EscalationReviewSubmission(
            id=uuid4(),
            case_id=case.id,
            reviewer_id=actor.id,
            selected_objective_run_id=case.selected_objective_run_id,
            selected_llm_run_id=case.selected_llm_run_id,
            criterion_ids=case.required_criteria,
            outcome=HumanReviewOutcome.EVIDENCE_SUFFICIENT.value,
            rationale="PRIVATE_REVIEW_RATIONALE_DO_NOT_DISCLOSE",
            decision_contract_version=REVIEW_DECISION_CONTRACT_VERSION,
        )
        db_session.add(review)
        db_session.flush()
        review_id = review.id
    for sequence, event_type in enumerate(event_types, start=1):
        db_session.add(EscalationReviewEvent(
            id=uuid4(),
            case_id=case.id,
            sequence=sequence,
            event_type=event_type,
            actor_id=actor.id,
            reviewer_id=actor.id,
            review_submission_id=review_id if event_type == "REVIEW_SUBMITTED" else None,
        ))
    db_session.commit()


@pytest.mark.parametrize(
    ("sources", "objective_passed"),
    [
        (("OBJECTIVE",), True),
        (("OBJECTIVE",), False),
        (("LLM",), True),
        (("OBJECTIVE", "LLM"), True),
    ],
)
def test_release_snapshots_only_supported_student_feedback(
    db_session,
    objective_records,
    users,
    sources,
    objective_passed,
):
    context = _prepared_grade(
        db_session,
        objective_records,
        users["instructor"],
        sources,
        objective_passed=objective_passed,
    )
    original_percentage = context["final_grade"].final_percentage
    release = release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )

    assert release.final_grade_id == context["final_grade"].id
    assert release.feedback_snapshot["final_grade_id"] == str(context["final_grade"].id)
    assert release.feedback_snapshot["final_percentage"] == format(original_percentage, ".2f")
    assert set(release.feedback_snapshot) == {
        "final_grade_id",
        "policy_version",
        "final_percentage",
        "summary",
        "objective_summary",
    }
    if "OBJECTIVE" in sources:
        objective_summary = release.feedback_snapshot["objective_summary"]
        assert objective_summary["total_tests"] == 2
        assert objective_summary["passed_tests"] == (2 if objective_passed else 0)
        assert objective_summary["failed_tests"] == (0 if objective_passed else 2)
    else:
        assert release.feedback_snapshot["objective_summary"] is None
    assert "PRIVATE" not in json.dumps(release.feedback_snapshot)
    assert "Synthetic private explanation" not in json.dumps(release.feedback_snapshot)
    assert "Synthetic private suggestion" not in json.dumps(release.feedback_snapshot)
    assert context["submission"].status == "GRADED"
    assert db_session.get(FinalGrade, context["final_grade"].id).final_percentage == original_percentage


def test_release_retry_is_idempotent_and_conflicting_grade_identity_rejected(
    db_session,
    objective_records,
    users,
    monkeypatch,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    args = (
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
    )
    first = release_persisted_grade(db_session, *args, actor=users["instructor"])
    monkeypatch.setattr(grade_release_service, "RELEASE_POLICY_VERSION", "next-release-policy")
    monkeypatch.setattr(grade_release_service, "FEEDBACK_POLICY_VERSION", "next-feedback-policy")
    retry = release_persisted_grade(db_session, *args, actor=users["instructor"])
    assert retry.id == first.id

    with pytest.raises(GradeReleaseWorkflowError) as error:
        release_persisted_grade(
            db_session,
            args[0],
            args[1],
            uuid4(),
            actor=users["instructor"],
        )
    assert error.value.reason_code == "GRADE_RELEASE_CONFLICT"
    assert db_session.scalar(select(GradeRelease.id)) == first.id


def test_release_rechecks_admin_authorization_but_rejects_ta_and_student(
    db_session,
    objective_records,
    users,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    args = (context["assignment"].id, context["submission"].id, context["final_grade"].id)
    for actor in (users["ta"], users["student"], users["other_instructor"]):
        with pytest.raises(HTTPException):
            release_persisted_grade(db_session, *args, actor=actor)
    release = release_persisted_grade(db_session, *args, actor=users["admin"])
    assert release.released_by_id == users["admin"].id


def test_release_rejects_missing_grade_and_non_submitted_state(
    db_session,
    objective_records,
    users,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    with pytest.raises(GradeReleaseWorkflowError) as missing:
        release_persisted_grade(
            db_session,
            context["assignment"].id,
            context["submission"].id,
            uuid4(),
            actor=users["instructor"],
        )
    assert missing.value.reason_code == "FINAL_GRADE_NOT_FOUND"

    context["submission"].status = "FAILED"
    db_session.commit()
    with pytest.raises(GradeReleaseWorkflowError) as ineligible:
        release_persisted_grade(
            db_session,
            context["assignment"].id,
            context["submission"].id,
            context["final_grade"].id,
            actor=users["instructor"],
        )
    assert ineligible.value.reason_code == "SUBMISSION_STATUS_INELIGIBLE"
    assert db_session.scalar(select(GradeRelease.id)) is None


def test_release_rejects_cross_assignment_identity(db_session, objective_records, users):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    with pytest.raises(HTTPException) as error:
        release_persisted_grade(
            db_session,
            uuid4(),
            context["submission"].id,
            context["final_grade"].id,
            actor=users["instructor"],
        )
    assert error.value.status_code == 404


@pytest.mark.parametrize("source", ["OBJECTIVE", "LLM"])
def test_active_grading_work_blocks_release(db_session, objective_records, users, source):
    context = _prepared_grade(db_session, objective_records, users["instructor"], (source,))
    if source == "OBJECTIVE":
        active = ObjectiveGradingRun(
            assignment_id=context["assignment"].id,
            submission_id=context["submission"].id,
            status=RunStatus.QUEUED,
            total_tests=2,
            passed_tests=0,
            failed_tests=0,
            correctness_percentage=None,
            engine_version="objective-test-v1",
            comparison_policy_version="text-v1",
            execution_engine_version="cpp-test-v1",
            configuration_version=context["final_grade"].configuration_version,
            source_sha256=hashlib.sha256(context["submission"].source_code.encode()).hexdigest(),
            language=context["submission"].language.value,
            previous_submission_status="SUBMITTED",
            execution_settings={},
        )
    else:
        active = LLMGradingRun(
            assignment_id=context["assignment"].id,
            submission_id=context["submission"].id,
            status="RUNNING",
            provider="test-provider",
            model="test-model",
            prompt_version="test-prompt-v1",
            rubric_snapshot=[],
            rubric_sha256="a" * 64,
            assignment_snapshot={},
            source_sha256=hashlib.sha256(context["submission"].source_code.encode()).hexdigest(),
            configuration_version=context["final_grade"].configuration_version,
            language=context["submission"].language.value,
        )
    db_session.add(active)
    db_session.commit()

    with pytest.raises(GradeReleaseWorkflowError) as error:
        release_persisted_grade(
            db_session,
            context["assignment"].id,
            context["submission"].id,
            context["final_grade"].id,
            actor=users["instructor"],
        )
    assert error.value.reason_code == "ACTIVE_GRADING_WORK"


def test_historical_final_grade_ignores_later_configuration_changes(
    db_session,
    objective_records,
    users,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    original_version = context["final_grade"].configuration_version
    context["assignment"].grading_config_version += 1
    context["assignment"].title = "Changed after finalization"
    db_session.commit()

    release = release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    assert release.final_grade_id == context["final_grade"].id
    assert context["final_grade"].configuration_version == original_version


@pytest.mark.parametrize(
    "outcome",
    [
        None,
        HumanReviewOutcome.EVIDENCE_INSUFFICIENT,
        HumanReviewOutcome.INCONCLUSIVE,
    ],
)
def test_unresolved_or_adverse_applicable_reviews_block_release(
    db_session,
    objective_records,
    users,
    outcome,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("LLM",))
    case = _add_case(db_session, context, users["instructor"])
    if outcome is not None:
        _resolve_case(db_session, case, users["instructor"], outcome)

    with pytest.raises(GradeReleaseWorkflowError) as error:
        release_persisted_grade(
            db_session,
            context["assignment"].id,
            context["submission"].id,
            context["final_grade"].id,
            actor=users["instructor"],
        )
    assert error.value.reason_code in {
        "APPLICABLE_REVIEW_NOT_RESOLVED",
        "APPLICABLE_REVIEW_ADVERSE",
    }
    assert db_session.scalar(select(GradeRelease.id)) is None


@pytest.mark.parametrize("state", ["ASSIGNED", "IN_REVIEW", "REVIEW_SUBMITTED"])
def test_each_unresolved_review_state_blocks_release(
    db_session,
    objective_records,
    users,
    state,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("LLM",))
    case = _add_case(db_session, context, users["instructor"], key_suffix=state)
    _advance_case(db_session, case, users["instructor"], state)

    with pytest.raises(GradeReleaseWorkflowError) as error:
        release_persisted_grade(
            db_session,
            context["assignment"].id,
            context["submission"].id,
            context["final_grade"].id,
            actor=users["instructor"],
        )
    assert error.value.reason_code == "APPLICABLE_REVIEW_NOT_RESOLVED"


def test_sufficient_review_clears_only_its_blocker_and_rationale_stays_private(
    db_session,
    objective_records,
    users,
):
    context = _prepared_grade(
        db_session,
        objective_records,
        users["instructor"],
        ("OBJECTIVE", "LLM"),
    )
    case = _add_case(db_session, context, users["instructor"])
    _resolve_case(
        db_session,
        case,
        users["instructor"],
        HumanReviewOutcome.EVIDENCE_SUFFICIENT,
    )
    release = release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    assert release.eligibility_snapshot["applicable_reviews"][0]["outcome"] == "EVIDENCE_SUFFICIENT"
    assert "PRIVATE_REVIEW_RATIONALE" not in json.dumps(release.eligibility_snapshot)


def test_all_applicable_cases_are_checked(db_session, objective_records, users):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("LLM",))
    sufficient = _add_case(db_session, context, users["instructor"], key_suffix="sufficient")
    adverse = _add_case(db_session, context, users["instructor"], key_suffix="adverse")
    _resolve_case(db_session, sufficient, users["instructor"], HumanReviewOutcome.EVIDENCE_SUFFICIENT)
    _resolve_case(db_session, adverse, users["instructor"], HumanReviewOutcome.INCONCLUSIVE)

    with pytest.raises(GradeReleaseWorkflowError) as error:
        release_persisted_grade(
            db_session,
            context["assignment"].id,
            context["submission"].id,
            context["final_grade"].id,
            actor=users["instructor"],
        )
    assert error.value.reason_code == "APPLICABLE_REVIEW_ADVERSE"


@pytest.mark.parametrize("source", ["OBJECTIVE", "LLM"])
def test_grading_enqueue_is_rejected_after_finalization(db_session, objective_records, users, source):
    context = _prepared_grade(db_session, objective_records, users["instructor"], (source,))
    if source == "OBJECTIVE":
        with pytest.raises(GradingError, match="Finalized submissions cannot be graded again"):
            enqueue_objective_grading(
                db_session,
                context["assignment"].id,
                context["submission"].id,
                actor=users["instructor"],
            )
    else:
        with pytest.raises(GradingError, match="Finalized submissions cannot be graded again"):
            enqueue_llm_grading(
                db_session,
                context["assignment"].id,
                context["submission"].id,
                actor=users["instructor"],
            )
    assert db_session.scalar(select(FinalGrade.id)) == context["final_grade"].id


def test_release_insert_failure_rolls_back_status_transition(
    db_session,
    objective_records,
    users,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))

    def fail_release_flush(session, _flush_context, _instances):
        if any(isinstance(item, GradeRelease) for item in session.new):
            raise IntegrityError("injected release persistence failure", {}, RuntimeError("test"))

    event.listen(db_session, "before_flush", fail_release_flush)
    try:
        with pytest.raises(GradeReleaseWorkflowError) as error:
            release_persisted_grade(
                db_session,
                context["assignment"].id,
                context["submission"].id,
                context["final_grade"].id,
                actor=users["instructor"],
            )
        assert error.value.reason_code == "GRADE_RELEASE_CONFLICT"
    finally:
        event.remove(db_session, "before_flush", fail_release_flush)
    db_session.expire_all()
    assert db_session.get(Submission, context["submission"].id).status == "SUBMITTED"
    assert db_session.scalar(select(GradeRelease.id)) is None


def test_release_is_orm_immutable(db_session, objective_records, users):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    release = release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    release.feedback_snapshot = {"final_percentage": "0.00"}
    with pytest.raises(ValueError, match="Grade releases are immutable"):
        db_session.commit()
    db_session.rollback()


def test_release_endpoint_authorizes_staff_and_does_not_return_private_snapshots(
    client,
    db_session,
    objective_records,
    users,
    token_for,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    path = (
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/final-grade/release"
    )
    payload = {"final_grade_id": str(context["final_grade"].id)}

    for role in ("ta", "student", "other_instructor"):
        client.headers["Authorization"] = "Bearer " + token_for(role)
        denied = client.post(path, json=payload)
        assert denied.status_code in {403, 404}

    client.headers["Authorization"] = "Bearer " + token_for("admin")
    response = client.post(path, json=payload)
    assert response.status_code == 200
    assert response.json()["released_by_id"] == str(users["admin"].id)
    assert "feedback_snapshot" not in response.json()
    assert "eligibility_snapshot" not in response.json()


def test_release_endpoint_requires_authentication(
    raw_client,
    db_session,
    objective_records,
    users,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    response = raw_client.post(
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/final-grade/release",
        json={"final_grade_id": str(context["final_grade"].id)},
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("sources", "objective_passed", "expected_percentage"),
    [
        (("OBJECTIVE",), False, "0.00"),
        (("OBJECTIVE",), True, "100.00"),
        (("LLM",), True, "100.00"),
        (("OBJECTIVE", "LLM"), False, "50.00"),
        (("OBJECTIVE", "LLM"), True, "100.00"),
    ],
)
def test_student_reads_only_own_released_grade_and_approved_feedback(
    client,
    db_session,
    objective_records,
    users,
    token_for,
    sources,
    objective_passed,
    expected_percentage,
):
    context = _prepared_grade(
        db_session,
        objective_records,
        users["instructor"],
        sources,
        objective_passed=objective_passed,
    )
    release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    client.headers["Authorization"] = "Bearer " + token_for("student")
    response = client.get(
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/released-grade"
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "assignment_id",
        "submission_id",
        "final_percentage",
        "feedback",
        "objective_summary",
    }
    assert body["assignment_id"] == str(context["assignment"].id)
    assert body["submission_id"] == str(context["submission"].id)
    assert body["final_percentage"] == expected_percentage
    assert body["feedback"] == f"Final grade: {expected_percentage}%."
    if "OBJECTIVE" in sources:
        counts = body["objective_summary"]
        expected_passed = 2 if objective_passed else 0
        expected_failed = 0 if objective_passed else 2
        assert counts == {
            "total_tests": 2,
            "passed_tests": expected_passed,
            "failed_tests": expected_failed,
            "summary": (
                f"Automated tests: {expected_passed} passed, "
                f"{expected_failed} failed out of 2."
            ),
        }
    else:
        assert body["objective_summary"] is None
    for private_value in (
        "request_fingerprint",
        "eligibility_snapshot",
        "configuration_sha256",
        "objective_run_id",
        "llm_run_id",
        "Synthetic private explanation",
        "Synthetic private suggestion",
        "hidden-test",
    ):
        assert private_value not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_student_response_never_discloses_private_review_rationale(
    client,
    db_session,
    objective_records,
    users,
    token_for,
):
    context = _prepared_grade(
        db_session,
        objective_records,
        users["instructor"],
        ("OBJECTIVE", "LLM"),
    )
    case = _add_case(db_session, context, users["instructor"], key_suffix="student-private")
    _resolve_case(
        db_session,
        case,
        users["instructor"],
        HumanReviewOutcome.EVIDENCE_SUFFICIENT,
    )
    release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    client.headers["Authorization"] = "Bearer " + token_for("student")
    response = client.get(
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/released-grade"
    )
    assert response.status_code == 200
    assert "PRIVATE_REVIEW_RATIONALE_DO_NOT_DISCLOSE" not in response.text


def test_unreleased_foreign_missing_and_cross_assignment_records_share_404(
    client,
    db_session,
    objective_records,
    users,
    token_for,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    foreign_submission = Submission(
        assignment_id=context["assignment"].id,
        student_id=users["other_student"].id,
        submission_number=1,
        source_code="private foreign source",
        language=context["submission"].language,
    )
    db_session.add(foreign_submission)
    db_session.commit()
    client.headers["Authorization"] = "Bearer " + token_for("student")

    requests = [
        (
            context["assignment"].id,
            context["submission"].id,
        ),
        (
            context["assignment"].id,
            foreign_submission.id,
        ),
        (
            context["assignment"].id,
            uuid4(),
        ),
        (
            uuid4(),
            context["submission"].id,
        ),
    ]
    responses = [
        client.get(
            f"/assignments/{assignment_id}/submissions/{submission_id}/released-grade"
        )
        for assignment_id, submission_id in requests
    ]
    assert all(response.status_code == 404 for response in responses)
    assert {response.json()["detail"] for response in responses} == {"Released grade not found"}

    context["submission"].status = "GRADED"
    db_session.commit()
    graded_without_release = client.get(
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/released-grade"
    )
    assert graded_without_release.status_code == 404
    assert graded_without_release.json() == responses[0].json()


@pytest.mark.parametrize("role", ["instructor", "admin", "ta"])
def test_authenticated_nonstudents_cannot_read_student_release_route(
    client,
    db_session,
    objective_records,
    users,
    token_for,
    role,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    client.headers["Authorization"] = "Bearer " + token_for(role)
    response = client.get(
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/released-grade"
    )
    assert response.status_code == 403


def test_student_release_route_requires_authentication(
    raw_client,
    objective_records,
):
    response = raw_client.get(
        f"/assignments/{objective_records.assignment.id}/submissions/"
        f"{objective_records.submission.id}/released-grade"
    )
    assert response.status_code == 401


def test_student_cannot_read_another_students_released_grade(
    client,
    db_session,
    objective_records,
    users,
    token_for,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    client.headers["Authorization"] = "Bearer " + token_for("other_student")
    response = client.get(
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/released-grade"
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Released grade not found"}


def test_student_grade_endpoint_is_published_in_openapi(raw_client):
    document = raw_client.get("/openapi.json").json()
    path = "/assignments/{assignment_id}/submissions/{submission_id}/released-grade"
    assert "get" in document["paths"][path]
    assert document["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/StudentReleasedGradeResponse"
    )


@pytest.mark.parametrize(
    "corruption",
    ["unexpected-field", "unsafe-text", "percentage-mismatch", "objective-count-mismatch", "not-an-object"],
)
def test_malformed_feedback_snapshots_fail_closed(
    client,
    db_session,
    objective_records,
    users,
    token_for,
    corruption,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    release = release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    snapshot = dict(release.feedback_snapshot)
    if corruption == "unexpected-field":
        snapshot["private_data"] = "must not be serialized"
    elif corruption == "unsafe-text":
        snapshot["summary"] = "<script>alert(1)</script>"
    elif corruption == "percentage-mismatch":
        snapshot["final_percentage"] = "99.99"
    elif corruption == "objective-count-mismatch":
        objective = dict(snapshot["objective_summary"])
        objective["passed_tests"] = 99
        snapshot["objective_summary"] = objective
    elif corruption == "not-an-object":
        snapshot = ["unexpected", "snapshot"]
    db_session.execute(
        update(GradeRelease)
        .where(GradeRelease.id == release.id)
        .values(feedback_snapshot=snapshot)
    )
    db_session.commit()
    client.headers["Authorization"] = "Bearer " + token_for("student")
    response = client.get(
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/released-grade"
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Released grade not found"}


def test_historical_released_grade_read_ignores_later_configuration_changes(
    client,
    db_session,
    objective_records,
    users,
    token_for,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    context["assignment"].grading_config_version += 1
    context["assignment"].title = "Later configuration"
    db_session.commit()
    client.headers["Authorization"] = "Bearer " + token_for("student")

    response = client.get(
        f"/assignments/{context['assignment'].id}/submissions/"
        f"{context['submission'].id}/released-grade"
    )
    assert response.status_code == 200
    assert response.json()["final_percentage"] == "100.00"


def test_student_grade_service_is_read_only(
    db_session,
    objective_records,
    users,
):
    context = _prepared_grade(db_session, objective_records, users["instructor"], ("OBJECTIVE",))
    release_persisted_grade(
        db_session,
        context["assignment"].id,
        context["submission"].id,
        context["final_grade"].id,
        actor=users["instructor"],
    )
    statements = []

    def capture_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement.lstrip().split(" ", 1)[0].upper())

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", capture_statement)
    try:
        response = get_student_released_grade(
            db_session,
            context["assignment"].id,
            context["submission"].id,
            actor=users["student"],
        )
    finally:
        event.remove(engine, "before_cursor_execute", capture_statement)
    db_session.expire_all()
    assert response.final_percentage == context["final_grade"].final_percentage
    assert db_session.get(Submission, context["submission"].id).status == "GRADED"
    assert not any(statement in {"INSERT", "UPDATE", "DELETE", "REPLACE"} for statement in statements)
