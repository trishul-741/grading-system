"""Persisted-input Phase 12B tests using isolated SQLite fixtures."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from app.enums import EvaluationType, TestStatus as CASE_STATUS
from app.grading.enums import RunStatus, TestOutcome as ObjectiveOutcome
from app.models import Submission
from app.models.escalation import EscalationCase
from app.models.escalation_review import EscalationReviewEvent, EscalationReviewSubmission
from app.models.final_grade import FinalGrade
from app.models.grade_aggregation import GradeAggregationApproval
from app.models.llm_grading import LLMGradingRun, LLMCriterionResult
from app.models.objective_grading import ObjectiveGradingRun, ObjectiveTestResult
from app.models.rubric import Rubric
from app.reliability.evidence import EvidenceSource
from app.reliability.human_review import HumanReviewOutcome, REVIEW_DECISION_CONTRACT_VERSION
from app.schemas.assignment import AssignmentUpdate
from app.schemas.grade_aggregation import (
    CriterionSourceMappingInput,
    GradeAggregationApprovalCreate,
)
from app.schemas.rubric import RubricCreate, RubricUpdate
from app.schemas.test_case import TestCaseCreate as CaseCreate
from app.schemas.test_case import TestCaseUpdate as CaseUpdate
from app.services.assignment_service import update_assignment
from app.services.grade_aggregation_service import (
    GradeAggregationWorkflowError,
    approve_grade_aggregation_configuration,
    calculate_persisted_grade_candidate,
)
from app.services.final_grade_service import (
    FinalGradeWorkflowError,
    finalize_persisted_grade,
    get_finalized_grade,
)
from app.services.rubric_service import create_rubric, delete_rubric, update_rubric
from app.services.test_case_service import (
    approve_test_case,
    create_test_case,
    delete_test_case,
    reject_test_case,
    update_test_case,
    validate_test_case,
)


def add_rubrics(db_session, assignment, specs):
    results = []
    for index, (name, evaluation_type, weight, maximum) in enumerate(specs):
        rubric = Rubric(
            assignment_id=assignment.id,
            criterion=name,
            description=f"Criterion {name}",
            max_marks=Decimal(maximum),
            weight=Decimal(weight),
            evaluation_type=evaluation_type,
            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=index),
        )
        db_session.add(rubric)
        db_session.flush()
        results.append(rubric)
    db_session.commit()
    return results


def approval_request(rubrics, tests, *, scopes=None, test_ids=None, confirmed=True):
    scopes = scopes or {}
    test_ids = tuple(test.id for test in tests) if test_ids is None else tuple(test_ids)
    mappings = []
    for rubric in rubrics:
        source = (
            EvidenceSource.OBJECTIVE
            if rubric.evaluation_type == EvaluationType.TEST
            else EvidenceSource.LLM
        )
        mappings.append(CriterionSourceMappingInput(
            criterion_id=rubric.id,
            source=source,
            objective_test_ids=test_ids if source == EvidenceSource.OBJECTIVE else (),
            semantic_scope_ids=tuple(scopes.get(rubric.id, (f"scope-{rubric.id}",))),
            semantic_scope_statement=f"Distinct grading scope for {rubric.criterion}",
        ))
    return GradeAggregationApprovalCreate(
        mappings=tuple(mappings),
        semantic_non_overlap_confirmed=confirmed,
    )


def approve(db_session, assignment, rubrics, tests, actor, **kwargs):
    return approve_grade_aggregation_configuration(
        db_session,
        assignment.id,
        approval_request(rubrics, tests, **kwargs),
        actor=actor,
    )


def add_objective_run(db_session, records, version, *, passed=None, status=RunStatus.COMPLETED):
    tests = sorted(
        [test for test in records.assignment.test_cases if test.status == CASE_STATUS.APPROVED],
        key=lambda item: (item.created_at, item.id),
    )
    passed = len(tests) if passed is None else passed
    percentage = (
        (Decimal(passed) / Decimal(len(tests)) * Decimal("100")).quantize(
            Decimal("0.001"), rounding=ROUND_HALF_UP,
        )
        if status == RunStatus.COMPLETED
        else None
    )
    source_hash = hashlib.sha256(records.submission.source_code.encode("utf-8")).hexdigest()
    run = ObjectiveGradingRun(
        assignment_id=records.assignment.id,
        submission_id=records.submission.id,
        status=status,
        total_tests=len(tests),
        passed_tests=passed if status == RunStatus.COMPLETED else 0,
        failed_tests=len(tests) - passed if status == RunStatus.COMPLETED else 0,
        correctness_percentage=percentage,
        queued_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
        engine_version="objective-v1",
        comparison_policy_version="text-v1",
        execution_engine_version="docker-cpp-v1",
        configuration_version=version,
        error_category="INFRASTRUCTURE" if status == RunStatus.INCOMPLETE else None,
        source_sha256=source_hash,
        language=records.submission.language.value,
        previous_submission_status="SUBMITTED",
        execution_settings={},
    )
    run.results = [
        ObjectiveTestResult(
            test_case_id=test.id,
            test_case_id_snapshot=test.id,
            position=index,
            visibility=test.visibility,
            input_data=test.input,
            expected_output=test.expected_output,
            outcome=(
                ObjectiveOutcome.PASSED if index <= passed else ObjectiveOutcome.WRONG_ANSWER
            ) if status == RunStatus.COMPLETED else ObjectiveOutcome.PENDING,
        )
        for index, test in enumerate(tests, start=1)
    ]
    db_session.add(run)
    db_session.commit()
    return run


def add_llm_run(db_session, records, rubrics, version, awards, *, evidence_sufficient=True):
    llm_rubrics = sorted(
        [rubric for rubric in rubrics if rubric.evaluation_type == EvaluationType.LLM],
        key=lambda item: (item.created_at, item.id),
    )
    rubric_snapshot = [
        {
            "criterion_id": str(rubric.id),
            "name": rubric.criterion,
            "description": rubric.description,
            "max_marks": format(Decimal(str(rubric.max_marks)), ".2f"),
            "weight": format(Decimal(str(rubric.weight)), ".2f"),
            "evaluation_type": "LLM",
        }
        for rubric in llm_rubrics
    ]
    assignment_snapshot = {
        "description": records.assignment.description,
        "constraints": records.assignment.constraints,
        "language": records.submission.language.value,
        "input_format": records.assignment.input_format,
        "output_format": records.assignment.output_format,
    }
    digest = hashlib.sha256(json.dumps(
        rubric_snapshot,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    raw = sum((Decimal(awards[rubric.id]) for rubric in llm_rubrics), Decimal("0"))
    maximum = sum((Decimal(str(rubric.max_marks)) for rubric in llm_rubrics), Decimal("0"))
    percentage = (raw / maximum * Decimal("100")).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP,
    )
    run = LLMGradingRun(
        assignment_id=records.assignment.id,
        submission_id=records.submission.id,
        status="COMPLETED",
        provider="test-provider",
        model="test-model",
        prompt_version="llm-rubric-v1",
        rubric_snapshot=rubric_snapshot,
        rubric_sha256=digest,
        assignment_snapshot=assignment_snapshot,
        source_sha256=hashlib.sha256(records.submission.source_code.encode("utf-8")).hexdigest(),
        configuration_version=version,
        language=records.submission.language.value,
        queued_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
        validated_criterion_count=len(llm_rubrics),
        llm_raw_score=raw,
        llm_maximum_score=maximum,
        llm_percentage=percentage,
        adversarial_indicators=[],
        attempt_count=1,
    )
    run.results = [
        LLMCriterionResult(
            criterion_id_snapshot=rubric.id,
            position=index,
            name=rubric.criterion,
            description=rubric.description,
            max_marks=Decimal(str(rubric.max_marks)),
            awarded_marks=Decimal(awards[rubric.id]),
            explanation="Synthetic validated result.",
            evidence=[{"kind": "INTERPRETATION", "description": "Synthetic evidence."}],
            suggestions=[],
            evidence_sufficient=evidence_sufficient,
        )
        for index, rubric in enumerate(llm_rubrics, start=1)
    ]
    db_session.add(run)
    db_session.commit()
    return run


def add_review_case(db_session, records, llm_run, llm_criterion, users, outcome=None):
    case = EscalationCase(
        assignment_id=records.assignment.id,
        submission_id=records.submission.id,
        selected_objective_run_id=None,
        selected_llm_run_id=llm_run.id,
        required_sources=["LLM"],
        required_criteria=[str(llm_criterion.id)],
        evidence_outcome="INSUFFICIENT_EVIDENCE",
        recommendation="HUMAN_REVIEW_CANDIDATE",
        reason_codes=[
            "LLM_CRITERION_EVIDENCE_INSUFFICIENT",
            "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT",
            "COMPLETED_REQUIRED_EVIDENCE_INSUFFICIENT",
        ],
        evidence_contract_version="evidence-sufficiency-10a-v1",
        recommendation_contract_version="human-escalation-11a-v1",
        idempotency_key=uuid4().hex + uuid4().hex,
        created_by=users["instructor"].id,
    )
    db_session.add(case)
    db_session.commit()
    if outcome is None:
        return case

    reviewer_id = users["instructor"].id
    review = EscalationReviewSubmission(
        case_id=case.id,
        reviewer_id=reviewer_id,
        selected_llm_run_id=llm_run.id,
        criterion_ids=[str(llm_criterion.id)],
        outcome=outcome.value,
        rationale="Synthetic review rationale.",
        decision_contract_version=REVIEW_DECISION_CONTRACT_VERSION,
    )
    db_session.add(review)
    db_session.flush()
    db_session.add_all([
        EscalationReviewEvent(
            case_id=case.id, sequence=1, event_type="ASSIGNED",
            actor_id=users["instructor"].id, reviewer_id=reviewer_id,
        ),
        EscalationReviewEvent(
            case_id=case.id, sequence=2, event_type="IN_REVIEW",
            actor_id=reviewer_id, reviewer_id=reviewer_id,
        ),
        EscalationReviewEvent(
            case_id=case.id, sequence=3, event_type="REVIEW_SUBMITTED",
            actor_id=reviewer_id, reviewer_id=reviewer_id,
            review_submission_id=review.id,
        ),
        EscalationReviewEvent(
            case_id=case.id, sequence=4, event_type="RESOLVED",
            actor_id=users["instructor"].id, reviewer_id=reviewer_id,
        ),
    ])
    db_session.commit()
    return case


def prepare_combined(db_session, objective_records, users):
    first_test = objective_records.add_test("1", "1")
    second_test = objective_records.add_test("2", "2")
    rubrics = add_rubrics(db_session, objective_records.assignment, [
        ("Objective", EvaluationType.TEST, "40.00", "10.00"),
        ("Design", EvaluationType.LLM, "60.00", "10.00"),
    ])
    approval = approve(
        db_session, objective_records.assignment, rubrics,
        [first_test, second_test], users["instructor"],
    )
    objective = add_objective_run(
        db_session, objective_records, approval.configuration_version, passed=1,
    )
    llm = add_llm_run(
        db_session,
        objective_records,
        rubrics,
        approval.configuration_version,
        {rubrics[1].id: "8.00"},
    )
    return rubrics, approval, objective, llm


def candidate(db_session, records, users, objective, llm):
    return calculate_persisted_grade_candidate(
        db_session,
        records.assignment.id,
        records.submission.id,
        objective_run_id=objective.id if objective else None,
        llm_run_id=llm.id if llm else None,
        actor=users["instructor"],
    )


def test_persisted_objective_only_uses_explicit_complete_test_mapping(
    db_session, objective_records, users,
):
    first = objective_records.add_test("a", "a")
    second = objective_records.add_test("b", "b")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [first, second], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version, passed=1)

    result = candidate(db_session, objective_records, users, run, None)

    assert result.candidate.percentage == Decimal("50.00")
    assert result.selected_run_ids == ((EvidenceSource.OBJECTIVE, run.id),)
    assert result.configuration_version == approval.configuration_version


def test_persisted_llm_only_uses_explicit_criterion_mapping(
    db_session, objective_records, users,
):
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Reasoning", EvaluationType.LLM, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [], users["instructor"])
    run = add_llm_run(
        db_session, objective_records, [rubric], approval.configuration_version,
        {rubric.id: "7.00"},
    )

    result = candidate(db_session, objective_records, users, None, run)

    assert result.candidate.percentage == Decimal("70.00")
    assert result.selected_run_ids == ((EvidenceSource.LLM, run.id),)


def test_persisted_combined_candidate_reuses_phase12a_formula_and_has_no_side_effects(
    db_session, objective_records, users,
):
    _, _, objective, llm = prepare_combined(
        db_session, objective_records, users,
    )
    status_before = objective_records.submission.status
    run_count_before = db_session.query(ObjectiveGradingRun).count()
    llm_count_before = db_session.query(LLMGradingRun).count()
    approval_count_before = db_session.query(GradeAggregationApproval).count()

    result = candidate(db_session, objective_records, users, objective, llm)

    assert result.candidate.percentage == Decimal("68.00")
    assert result.candidate.unrounded_percentage == Decimal("68.00000")
    assert objective_records.submission.status == status_before == "SUBMITTED"
    assert db_session.query(ObjectiveGradingRun).count() == run_count_before
    assert db_session.query(LLMGradingRun).count() == llm_count_before
    assert db_session.query(GradeAggregationApproval).count() == approval_count_before
    assert "FINAL_PERCENTAGE_ROUNDED_2DP_HALF_UP" in result.candidate.reason_codes


def test_rejects_missing_mapping_unapproved_existing_assignment_and_semantic_overlap(
    db_session, objective_records, users,
):
    first = objective_records.add_test("a", "a")
    second = objective_records.add_test("b", "b")
    rubrics = add_rubrics(db_session, objective_records.assignment, [
        ("Objective", EvaluationType.TEST, "50.00", "10.00"),
        ("Design", EvaluationType.LLM, "50.00", "10.00"),
    ])
    run = add_objective_run(db_session, objective_records, 0)
    with pytest.raises(GradeAggregationWorkflowError) as unapproved:
        candidate(db_session, objective_records, users, run, None)
    assert unapproved.value.reason_code == "MAPPING_NOT_APPROVED"

    incomplete = GradeAggregationApprovalCreate(
        mappings=(CriterionSourceMappingInput(
            criterion_id=rubrics[0].id,
            source=EvidenceSource.OBJECTIVE,
            objective_test_ids=(first.id,),
            semantic_scope_ids=("algorithm",),
            semantic_scope_statement="Objective correctness.",
        ),),
        semantic_non_overlap_confirmed=True,
    )
    with pytest.raises(GradeAggregationWorkflowError) as missing:
        approve_grade_aggregation_configuration(
            db_session, objective_records.assignment.id, incomplete,
            actor=users["instructor"],
        )
    assert missing.value.reason_code == "CRITERION_MAPPING_COVERAGE_INVALID"

    overlap = approval_request(
        rubrics,
        [first, second],
        scopes={
            rubrics[0].id: ("same-scope",),
            rubrics[1].id: ("SAME-SCOPE",),
        },
    )
    with pytest.raises(GradeAggregationWorkflowError) as duplicated_scope:
        approve_grade_aggregation_configuration(
            db_session, objective_records.assignment.id, overlap,
            actor=users["instructor"],
        )
    assert duplicated_scope.value.reason_code == "OVERLAPPING_SEMANTIC_SCOPE"


def test_rejects_duplicate_and_incompatible_mapping_entries(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    valid_item = approval_request([rubric], [test]).mappings[0]
    duplicate = GradeAggregationApprovalCreate(
        mappings=(valid_item, valid_item),
        semantic_non_overlap_confirmed=True,
    )
    with pytest.raises(GradeAggregationWorkflowError) as duplicate_error:
        approve_grade_aggregation_configuration(
            db_session, objective_records.assignment.id, duplicate,
            actor=users["instructor"],
        )
    assert duplicate_error.value.reason_code == "DUPLICATE_CRITERION_MAPPING"

    incompatible = GradeAggregationApprovalCreate(
        mappings=(valid_item.model_copy(update={"source": EvidenceSource.LLM}),),
        semantic_non_overlap_confirmed=True,
    )
    with pytest.raises(GradeAggregationWorkflowError) as incompatible_error:
        approve_grade_aggregation_configuration(
            db_session, objective_records.assignment.id, incompatible,
            actor=users["instructor"],
        )
    assert incompatible_error.value.reason_code == "INCOMPATIBLE_CRITERION_MAPPING"


def test_multiple_objective_criteria_share_score_and_require_complete_mapping(
    db_session, objective_records, users,
):
    first = objective_records.add_test("a", "a")
    second = objective_records.add_test("b", "b")
    rubrics = add_rubrics(db_session, objective_records.assignment, [
        ("Objective A", EvaluationType.TEST, "50.00", "10.00"),
        ("Objective B", EvaluationType.TEST, "50.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, rubrics, [first, second], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version, passed=1)
    result = candidate(db_session, objective_records, users, run, None)
    assert result.candidate.percentage == Decimal("50.00")
    assert result.selected_run_ids == ((EvidenceSource.OBJECTIVE, run.id),)
    with pytest.raises(GradeAggregationWorkflowError) as incomplete:
        approve(
            db_session, objective_records.assignment, rubrics, [first, second],
            users["instructor"], test_ids=(first.id,),
        )
    assert incomplete.value.reason_code == "OBJECTIVE_TEST_MAPPING_INCOMPLETE"


@pytest.mark.parametrize("role", ["student", "other_instructor", "ta"])
def test_mapping_approval_reuses_existing_assignment_manage_scope(
    db_session, objective_records, users, role,
):
    first = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    with pytest.raises(HTTPException):
        approve(db_session, objective_records.assignment, [rubric], [first], users[role])


def test_identical_mapping_reapproval_preserves_version_and_completed_evidence(db_session, objective_records, users):
    rubrics, approval, objective, llm = prepare_combined(db_session, objective_records, users)
    original_id, original_version = approval.id, approval.configuration_version
    tests = objective_records.assignment.test_cases
    repeated = approve(db_session, objective_records.assignment, rubrics, tests, users["instructor"])
    assert repeated.id == original_id
    assert repeated.configuration_version == original_version
    assert objective_records.assignment.grading_config_version == original_version
    assert db_session.query(GradeAggregationApproval).count() == 1
    assert candidate(db_session, objective_records, users, objective, llm).candidate.percentage == Decimal("68.00")

    changed = approve(db_session, objective_records.assignment, rubrics, tests, users["instructor"],
                      scopes={rubrics[0].id: ("revised-correctness-scope",)})
    assert changed.id != original_id
    assert changed.configuration_version == original_version + 1
    with pytest.raises(GradeAggregationWorkflowError):
        candidate(db_session, objective_records, users, objective, llm)


def test_final_grade_preview_is_read_only_and_rechecks_requirements(client, db_session, objective_records, users):
    _, approval, objective, llm = prepare_combined(db_session, objective_records, users)
    path = f"/assignments/{objective_records.assignment.id}/submissions/{objective_records.submission.id}/final-grade/preview"
    selection = {"objective_run_id": str(objective.id), "llm_run_id": str(llm.id)}
    preview = client.post(path, json=selection)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["final_percentage"] == "68.00"
    assert data["configuration_version"] == approval.configuration_version
    assert data["approval_id"] == str(approval.id)
    assert len(data["checks"]) == 6
    assert {component["source"] for component in data["components"]} == {"OBJECTIVE", "LLM"}
    assert preview.headers["cache-control"] == "no-store"
    assert db_session.query(FinalGrade).count() == 0

    add_objective_run(db_session, objective_records, approval.configuration_version, status=RunStatus.RUNNING)
    blocked = client.post(path, json=selection)
    assert blocked.status_code == 409, blocked.text
    assert "Active grading work" in blocked.text
    assert db_session.query(FinalGrade).count() == 0


def test_approval_survives_new_sessions_and_lost_response_retry(db_session, objective_records, users):
    from sqlalchemy import select, func
    from sqlalchemy.orm import Session
    from app.models import User
    from app.services.final_grade_service import preview_persisted_grade

    _, _, objective, llm = prepare_combined(db_session, objective_records, users)
    assignment_id, submission_id = objective_records.assignment.id, objective_records.submission.id
    actor_id = users['instructor'].id
    selection = {'objective_run_id': objective.id, 'llm_run_id': llm.id}
    engine = db_session.get_bind()
    db_session.rollback()

    # A preview does not depend on the browser or an earlier server session.
    with Session(engine) as restarted:
        preview = preview_persisted_grade(restarted, assignment_id, submission_id,
            actor=restarted.get(User, actor_id), **selection)
        assert preview.candidate.percentage == Decimal('68.00')
        assert restarted.scalar(select(func.count()).select_from(FinalGrade)) == 0
    with Session(engine) as restarted:
        grade = finalize_persisted_grade(restarted, assignment_id, submission_id,
            actor=restarted.get(User, actor_id), **selection)
        grade_id = grade.id
    # Simulate a committed request whose HTTP response was lost during restart.
    with Session(engine) as restarted:
        actor = restarted.get(User, actor_id)
        grade = get_finalized_grade(restarted, assignment_id, submission_id, actor=actor)
        assert grade.id == grade_id and grade.final_percentage == Decimal('68.00')
        repeated = finalize_persisted_grade(restarted, assignment_id, submission_id,
            actor=actor, **selection)
        assert repeated.id == grade_id
        assert restarted.scalar(select(func.count()).select_from(FinalGrade)) == 1


@pytest.mark.parametrize("role", ["student", "ta", "other_instructor"])
def test_final_grade_preview_requires_assignment_manager(client, token_for, db_session, objective_records, users, role):
    _, _, objective, llm = prepare_combined(db_session, objective_records, users)
    path = f"/assignments/{objective_records.assignment.id}/submissions/{objective_records.submission.id}/final-grade/preview"
    client.headers["Authorization"] = "Bearer " + token_for(users[role])
    denied = client.post(path, json={"objective_run_id": str(objective.id), "llm_run_id": str(llm.id)})
    assert denied.status_code in (403, 404)
    assert db_session.query(FinalGrade).count() == 0


def test_preview_rejects_client_supplied_grade(client, db_session, objective_records, users):
    _, _, objective, llm = prepare_combined(db_session, objective_records, users)
    path = f"/assignments/{objective_records.assignment.id}/submissions/{objective_records.submission.id}/final-grade/preview"
    response = client.post(path, json={"objective_run_id": str(objective.id), "llm_run_id": str(llm.id), "final_percentage": 100})
    assert response.status_code == 422
    assert db_session.query(FinalGrade).count() == 0


def test_mapping_approval_records_author_and_is_immutable(db_session, objective_records, users):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])

    assert approval.approved_by_id == users["instructor"].id
    assert approval.configuration_version == objective_records.assignment.grading_config_version == 1
    assert approval.semantic_non_overlap_confirmed is True
    with pytest.raises(ValueError, match="immutable"):
        approval.configuration_version = 99
        db_session.flush()
    db_session.rollback()


def test_configuration_mutations_stale_approval_and_old_runs_stay_ineligible(
    db_session, objective_records, users,
):
    first = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [first], users["instructor"])
    old_run = add_objective_run(db_session, objective_records, approval.configuration_version)

    rubric = db_session.get(Rubric, rubric.id)
    update_rubric(
        db_session, rubric,
        RubricUpdate(weight=99.00),
        actor=users["instructor"],
    )
    with pytest.raises(GradeAggregationWorkflowError) as stale_approval:
        candidate(db_session, objective_records, users, old_run, None)
    assert stale_approval.value.reason_code == "MAPPING_APPROVAL_STALE"

    updated = db_session.get(Rubric, rubric.id)
    update_rubric(
        db_session, updated,
        RubricUpdate(weight=100.00),
        actor=users["instructor"],
    )
    reapproval = approve(
        db_session, objective_records.assignment, [db_session.get(Rubric, rubric.id)],
        [first], users["instructor"],
    )
    with pytest.raises(GradeAggregationWorkflowError) as stale_run:
        candidate(db_session, objective_records, users, old_run, None)
    assert reapproval.configuration_version > old_run.configuration_version
    assert stale_run.value.reason_code == "OBJECTIVE_RUN_STALE"


def test_assignment_and_approved_test_mutations_advance_shared_revision(
    db_session, objective_records, users,
):
    first = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [first], users["instructor"])
    initial_version = approval.configuration_version

    update_assignment(
        db_session,
        objective_records.assignment,
        AssignmentUpdate(description="Changed."),
        actor=users["instructor"],
    )
    assert objective_records.assignment.grading_config_version == initial_version + 1

    updated_test = db_session.get(type(first), first.id)
    update_test_case(
        db_session,
        updated_test,
        CaseUpdate(expected_output="changed"),
        actor=users["instructor"],
    )
    assert objective_records.assignment.grading_config_version == initial_version + 2


def test_rubric_create_update_and_delete_advance_shared_revision(
    db_session, objective_records, users,
):
    rubric = create_rubric(
        db_session,
        objective_records.assignment.id,
        RubricCreate(
            criterion="Reasoning",
            description="Reasoning quality",
            max_marks=10,
            weight=100,
            evaluation_type=EvaluationType.LLM,
        ),
        actor=users["instructor"],
    )
    assert objective_records.assignment.grading_config_version == 1

    rubric = update_rubric(
        db_session,
        rubric,
        RubricUpdate(description="Updated reasoning"),
        actor=users["instructor"],
    )
    assert objective_records.assignment.grading_config_version == 2

    delete_rubric(db_session, rubric, actor=users["instructor"])
    assert objective_records.assignment.grading_config_version == 3


def test_approved_test_case_lifecycle_versions_approved_suite_changes(
    db_session, objective_records, users,
):
    test_case = create_test_case(
        db_session,
        objective_records.assignment.id,
        CaseCreate(input="input", expected_output="expected"),
        actor=users["instructor"],
    )
    assert objective_records.assignment.grading_config_version == 0

    test_case = validate_test_case(db_session, test_case, actor=users["instructor"])
    assert objective_records.assignment.grading_config_version == 0
    test_case = approve_test_case(db_session, test_case, actor=users["instructor"])
    assert objective_records.assignment.grading_config_version == 1

    test_case = update_test_case(
        db_session,
        test_case,
        CaseUpdate(expected_output="changed"),
        actor=users["instructor"],
    )
    assert objective_records.assignment.grading_config_version == 2
    test_case = validate_test_case(db_session, test_case, actor=users["instructor"])
    test_case = approve_test_case(db_session, test_case, actor=users["instructor"])
    assert objective_records.assignment.grading_config_version == 3

    test_case = reject_test_case(db_session, test_case, actor=users["instructor"])
    assert objective_records.assignment.grading_config_version == 4
    test_case = validate_test_case(db_session, test_case, actor=users["instructor"])
    test_case = approve_test_case(db_session, test_case, actor=users["instructor"])
    delete_test_case(db_session, test_case, actor=users["instructor"])
    assert objective_records.assignment.grading_config_version == 6


def test_approved_test_mutation_invalidates_mapping_approval_and_run(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version)

    update_test_case(
        db_session,
        db_session.get(type(test), test.id),
        CaseUpdate(expected_output="changed"),
        actor=users["instructor"],
    )
    with pytest.raises(GradeAggregationWorkflowError) as stale:
        candidate(db_session, objective_records, users, run, None)
    assert stale.value.reason_code == "MAPPING_APPROVAL_STALE"


def test_rejects_wrong_submission_run_and_stale_source_hash(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version)

    with pytest.raises(GradeAggregationWorkflowError) as wrong_submission:
        calculate_persisted_grade_candidate(
            db_session, objective_records.assignment.id, uuid4(),
            objective_run_id=run.id, llm_run_id=None, actor=users["instructor"],
        )
    assert wrong_submission.value.reason_code == "SUBMISSION_NOT_FOUND"

    with pytest.raises(GradeAggregationWorkflowError) as wrong_run:
        candidate(db_session, objective_records, users, None, None)
    assert wrong_run.value.reason_code == "RUN_SELECTION_INVALID"

    objective_records.submission.source_code += " // changed"
    db_session.commit()
    with pytest.raises(GradeAggregationWorkflowError) as stale:
        candidate(db_session, objective_records, users, run, None)
    assert stale.value.reason_code == "CANDIDATE_INPUT_INVALID"


@pytest.mark.parametrize(
    ("outcome", "expected_reason"),
    [
        (None, "APPLICABLE_REVIEW_NOT_RESOLVED"),
        (HumanReviewOutcome.EVIDENCE_INSUFFICIENT, "APPLICABLE_REVIEW_ADVERSE"),
        (HumanReviewOutcome.INCONCLUSIVE, "APPLICABLE_REVIEW_ADVERSE"),
    ],
)
def test_applicable_open_and_adverse_human_reviews_block_candidate(
    db_session, objective_records, users, outcome, expected_reason,
):
    _rubrics, _, objective, llm = prepare_combined(
        db_session, objective_records, users,
    )
    add_review_case(db_session, objective_records, llm, _rubrics[1], users, outcome)

    with pytest.raises(GradeAggregationWorkflowError) as blocked:
        candidate(db_session, objective_records, users, objective, llm)
    assert blocked.value.reason_code == expected_reason


def test_sufficient_review_clears_only_its_blocker_and_phase10_remains_required(
    db_session, objective_records, users,
):
    rubrics, _, objective, llm = prepare_combined(
        db_session, objective_records, users,
    )
    add_review_case(
        db_session, objective_records, llm, rubrics[1], users,
        HumanReviewOutcome.EVIDENCE_SUFFICIENT,
    )
    result = candidate(db_session, objective_records, users, objective, llm)
    assert result.candidate.percentage == Decimal("68.00")
    assert "RESOLVED_REVIEW_SUFFICIENT_NOT_GRADE_AUTHORITY" in result.reason_codes


def test_replacing_one_run_does_not_bypass_adverse_review_on_retained_llm_run(
    db_session, objective_records, users,
):
    rubrics, approval, _, llm = prepare_combined(
        db_session, objective_records, users,
    )
    add_review_case(
        db_session, objective_records, llm, rubrics[1], users,
        HumanReviewOutcome.EVIDENCE_INSUFFICIENT,
    )
    replacement_objective = add_objective_run(
        db_session, objective_records, approval.configuration_version, passed=2,
    )

    with pytest.raises(GradeAggregationWorkflowError) as blocked:
        candidate(db_session, objective_records, users, replacement_objective, llm)
    assert blocked.value.reason_code == "APPLICABLE_REVIEW_ADVERSE"


def test_new_explicit_llm_run_replaces_old_reviewed_evidence_but_still_needs_phase10(
    db_session, objective_records, users,
):
    rubrics, approval, objective, old_llm = prepare_combined(
        db_session, objective_records, users,
    )
    add_review_case(
        db_session, objective_records, old_llm, rubrics[1], users,
        HumanReviewOutcome.EVIDENCE_INSUFFICIENT,
    )
    new_llm = add_llm_run(
        db_session, objective_records, rubrics, approval.configuration_version,
        {rubrics[1].id: "9.00"},
    )
    result = candidate(db_session, objective_records, users, objective, new_llm)
    assert result.candidate.percentage == Decimal("74.00")


def test_resolved_sufficient_review_cannot_override_phase10_insufficiency(
    db_session, objective_records, users,
):
    rubrics = add_rubrics(db_session, objective_records.assignment, [
        ("Reasoning", EvaluationType.LLM, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, rubrics, [], users["instructor"])
    llm = add_llm_run(
        db_session, objective_records, rubrics, approval.configuration_version,
        {rubrics[0].id: "9.00"}, evidence_sufficient=False,
    )
    add_review_case(
        db_session, objective_records, llm, rubrics[0], users,
        HumanReviewOutcome.EVIDENCE_SUFFICIENT,
    )

    with pytest.raises(GradeAggregationWorkflowError) as insufficient:
        candidate(db_session, objective_records, users, None, llm)
    assert insufficient.value.reason_code == "PHASE10_EVIDENCE_INSUFFICIENT"


def test_rejects_operational_and_incomplete_numeric_runs(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    incomplete = add_objective_run(
        db_session, objective_records, approval.configuration_version,
        passed=0, status=RunStatus.INCOMPLETE,
    )

    with pytest.raises(GradeAggregationWorkflowError) as operational:
        candidate(db_session, objective_records, users, incomplete, None)
    assert operational.value.reason_code == "PHASE10_OPERATIONAL_FAILURE"


def test_candidate_service_requires_assignment_staff(
    db_session, objective_records, users,
):
    with pytest.raises(HTTPException):
        calculate_persisted_grade_candidate(
            db_session,
            objective_records.assignment.id,
            objective_records.submission.id,
            objective_run_id=None,
            llm_run_id=None,
            actor=users["student"],
        )


def test_rejects_missing_persisted_llm_criterion_result(
    db_session, objective_records, users,
):
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Reasoning", EvaluationType.LLM, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [], users["instructor"])
    llm = add_llm_run(
        db_session, objective_records, [rubric], approval.configuration_version,
        {rubric.id: "7.00"},
    )
    result = db_session.query(LLMCriterionResult).filter(
        LLMCriterionResult.run_id == llm.id,
    ).one()
    db_session.delete(result)
    db_session.commit()

    with pytest.raises(GradeAggregationWorkflowError) as missing:
        candidate(db_session, objective_records, users, None, llm)
    assert missing.value.reason_code == "CANDIDATE_INPUT_INVALID"


def test_approval_api_authentication_and_response_do_not_expose_test_contents(
    client, token_for, db_session, objective_records, users,
):
    from app.models.test_case import TestCase

    test = objective_records.add_test("hidden-input-should-not-leak", "hidden-output")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    request = approval_request([rubric], [test])
    response = client.post(
        f"/assignments/{objective_records.assignment.id}/grade-aggregation-approvals/",
        json=request.model_dump(mode="json"),
    )
    assert response.status_code == 201, response.text
    assert "hidden-input-should-not-leak" not in response.text
    assert "hidden-output" not in response.text

    client.headers["Authorization"] = "Bearer " + token_for(users["student"])
    denied = client.post(
        f"/assignments/{objective_records.assignment.id}/grade-aggregation-approvals/",
        json=request.model_dump(mode="json"),
    )
    assert denied.status_code == 403
    assert db_session.query(TestCase).filter(TestCase.id == test.id).count() == 1


def finalize(db_session, records, actor, objective=None, llm=None):
    return finalize_persisted_grade(
        db_session,
        records.assignment.id,
        records.submission.id,
        objective_run_id=objective.id if objective is not None else None,
        llm_run_id=llm.id if llm is not None else None,
        actor=actor,
    )


@pytest.mark.parametrize("source,status,other_submission", [
    ("objective", "QUEUED", False),
    ("objective", "RUNNING", False),
    ("llm", "QUEUED", False),
    ("llm", "RUNNING", False),
    ("objective", "INCOMPLETE", False),
    ("llm", "FAILED", False),
    ("objective", "QUEUED", True),
    ("llm", "RUNNING", True),
])
def test_finalization_active_work_scope(db_session, objective_records, users, source, status, other_submission):
    records = objective_records
    owner = users["instructor"]
    test = records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, records.assignment, [rubric], [test], owner)
    selected = add_objective_run(db_session, records, approval.configuration_version)
    submission = records.submission
    if other_submission:
        submission = Submission(
            assignment_id=submission.assignment_id, student_id=submission.student_id,
            submission_number=2, source_code=submission.source_code,
            language=submission.language, status="SUBMITTED",
        )
        db_session.add(submission)
        db_session.flush()

    common = {
        "assignment_id": records.assignment.id, "submission_id": submission.id,
        "status": status, "configuration_version": approval.configuration_version,
        "source_sha256": selected.source_sha256, "language": selected.language,
        "started_at": datetime.now(timezone.utc) if status == "RUNNING" else None,
        "completed_at": datetime.now(timezone.utc) if status in {"INCOMPLETE", "FAILED"} else None,
    }
    if source == "objective":
        additional = ObjectiveGradingRun(
            **common, engine_version=selected.engine_version, execution_settings={},
            previous_submission_status="SUBMITTED",
            comparison_policy_version=selected.comparison_policy_version,
            execution_engine_version=selected.execution_engine_version,
        )
    else:
        additional = LLMGradingRun(
            **common, provider="test-provider", model="test-model", prompt_version="llm-rubric-v1",
            rubric_snapshot=[], rubric_sha256="0" * 64, assignment_snapshot={},
        )
    db_session.add(additional)
    db_session.commit()

    final_grades = db_session.query(FinalGrade).filter_by(submission_id=records.submission.id)
    if not other_submission and status in {"QUEUED", "RUNNING"}:
        with pytest.raises(FinalGradeWorkflowError) as error:
            finalize(db_session, records, owner, selected)
        assert (error.value.status_code, error.value.reason_code) == (409, "ACTIVE_GRADING_WORK")
        assert final_grades.count() == 0
    else:
        grade = finalize(db_session, records, owner, selected)
        assert final_grades.one().id == grade.id
    db_session.refresh(additional)
    assert additional.status == status
    assert records.submission.status == "SUBMITTED"
    assert selected.status == RunStatus.COMPLETED


@pytest.mark.parametrize(
    ("passed", "expected_percentage"),
    [(0, Decimal("0.00")), (2, Decimal("100.00"))],
)
def test_finalizes_objective_grade_with_zero_and_maximum_without_status_change(
    db_session, objective_records, users, passed, expected_percentage,
):
    first = objective_records.add_test("a", "a")
    second = objective_records.add_test("b", "b")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(
        db_session, objective_records.assignment, [rubric], [first, second],
        users["instructor"],
    )
    run = add_objective_run(
        db_session, objective_records, approval.configuration_version, passed=passed,
    )

    grade = finalize(db_session, objective_records, users["instructor"], run)

    assert grade.final_percentage == expected_percentage
    assert grade.objective_run_id == run.id
    assert grade.llm_run_id is None
    assert grade.approval_id == approval.id
    assert grade.finalized_by_id == users["instructor"].id
    assert grade.aggregation_policy_version == "phase12a-weighted-source-v1"
    assert grade.evidence_contract_version == "evidence-sufficiency-10a-v1"
    assert grade.component_breakdown[0]["score_percentage"] == (
        "0.000" if passed == 0 else "100.000"
    )
    assert grade.component_breakdown[0]["objective_counts"]["total_tests"] == 2
    assert objective_records.submission.status == "SUBMITTED"
    assert db_session.query(FinalGrade).filter_by(submission_id=objective_records.submission.id).count() == 1


def test_finalizes_llm_only_and_persists_numeric_component_audit(
    db_session, objective_records, users,
):
    rubrics = add_rubrics(db_session, objective_records.assignment, [
        ("Reasoning", EvaluationType.LLM, "70.00", "10.00"),
        ("Clarity", EvaluationType.LLM, "30.00", "20.00"),
    ])
    approval = approve(
        db_session, objective_records.assignment, rubrics, [], users["instructor"],
    )
    run = add_llm_run(
        db_session,
        objective_records,
        rubrics,
        approval.configuration_version,
        {rubrics[0].id: "5.00", rubrics[1].id: "20.00"},
    )

    grade = finalize(db_session, objective_records, users["instructor"], llm=run)

    assert grade.final_percentage == Decimal("83.33")
    assert grade.objective_run_id is None
    assert grade.llm_run_id == run.id
    assert grade.component_breakdown[0]["llm_scores"]["raw_score"] == "25.00"
    assert grade.component_breakdown[0]["llm_scores"]["maximum_score"] == "30.00"
    assert len(grade.component_breakdown[0]["llm_scores"]["criteria"]) == 2
    assert grade.evidence_snapshot["outcome"] == "SUFFICIENT_EVIDENCE"
    assert grade.human_review_snapshot == {
        "contract_version": REVIEW_DECISION_CONTRACT_VERSION,
        "applicable_reviews": [],
    }


def test_finalizes_combined_grade_and_preserves_auditable_selection(
    db_session, objective_records, users,
):
    _rubrics, approval, objective, llm = prepare_combined(
        db_session, objective_records, users,
    )

    grade = finalize(
        db_session, objective_records, users["instructor"], objective, llm,
    )

    assert grade.final_percentage == Decimal("68.00")
    assert grade.configuration_version == approval.configuration_version
    assert grade.configuration_sha256 == approval.configuration_sha256
    assert grade.objective_run_id == objective.id
    assert grade.llm_run_id == llm.id
    assert grade.component_breakdown[0]["weighted_contribution"] == "20.00000"
    assert grade.component_breakdown[1]["weighted_contribution"] == "48.000000"
    assert "source_code" not in str(grade.component_breakdown)
    assert "prompt" not in str(grade.evidence_snapshot).lower()
    assert objective_records.submission.status == "SUBMITTED"


def test_finalization_rejects_unauthorized_actor_and_wrong_assignment_scope(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version)
    grade = finalize(db_session, objective_records, users["instructor"], run)

    with pytest.raises(HTTPException) as student_denied:
        get_finalized_grade(
            db_session, objective_records.assignment.id, objective_records.submission.id,
            actor=users["student"],
        )
    assert student_denied.value.status_code == 403

    from app.models import Assignment
    from app.enums import AssignmentStatus, ProgrammingLanguage

    unrelated = Assignment(
        created_by=users["instructor"].id,
        title="Unrelated assignment",
        description="A separate grading scope.",
        language=ProgrammingLanguage.CPP,
        status=AssignmentStatus.PUBLISHED,
    )
    db_session.add(unrelated)
    db_session.commit()
    with pytest.raises(HTTPException) as wrong_parent:
        get_finalized_grade(
            db_session, unrelated.id, objective_records.submission.id,
            actor=users["instructor"],
        )
    assert wrong_parent.value.status_code == 404
    assert grade.submission_id == objective_records.submission.id


def test_finalization_api_is_staff_manager_only_and_has_no_student_grade_view(
    client, token_for, db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version)
    path = (
        f"/assignments/{objective_records.assignment.id}/submissions/"
        f"{objective_records.submission.id}/final-grade/"
    )

    created = client.post(path, json={"objective_run_id": str(run.id)})
    assert created.status_code == 200, created.text
    assert created.headers["cache-control"] == "no-store"
    assert created.json()["final_percentage"] == "100.00"
    assert "source_code" not in created.json()

    repeated = client.post(path, json={"objective_run_id": str(run.id)})
    assert repeated.status_code == 200
    assert repeated.json()["id"] == created.json()["id"]

    client.headers["Authorization"] = "Bearer " + token_for(users["student"])
    denied = client.get(path)
    assert denied.status_code == 403
    denied_post = client.post(path, json={"objective_run_id": str(run.id)})
    assert denied_post.status_code == 403
    submission_response = client.get(
        f"/assignments/{objective_records.assignment.id}/submissions/"
        f"{objective_records.submission.id}"
    )
    assert submission_response.status_code == 200
    assert "final_percentage" not in submission_response.json()
    assert "final_grade" not in submission_response.json()


def test_identical_finalization_is_idempotent_and_conflicting_selection_is_rejected(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    first_run = add_objective_run(db_session, objective_records, approval.configuration_version)
    first = finalize(db_session, objective_records, users["instructor"], first_run)
    active = add_objective_run(
        db_session, objective_records, approval.configuration_version, status=RunStatus.RUNNING,
    )

    repeated = finalize(db_session, objective_records, users["instructor"], first_run)
    assert repeated.id == first.id
    assert repeated.request_fingerprint == first.request_fingerprint

    second_run = add_objective_run(
        db_session, objective_records, approval.configuration_version, passed=0,
    )
    with pytest.raises(FinalGradeWorkflowError) as conflict:
        finalize(db_session, objective_records, users["instructor"], second_run)
    assert conflict.value.reason_code == "FINAL_GRADE_CONFLICT"
    assert active.status == RunStatus.RUNNING
    assert db_session.query(FinalGrade).filter_by(submission_id=objective_records.submission.id).count() == 1


def test_candidate_is_revalidated_and_stale_configuration_cannot_be_finalized(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version)
    candidate(db_session, objective_records, users, run, None)

    update_assignment(
        db_session,
        objective_records.assignment,
        AssignmentUpdate(description="Configuration changed after candidate assessment."),
        actor=users["instructor"],
    )
    with pytest.raises(GradeAggregationWorkflowError) as stale:
        finalize(db_session, objective_records, users["instructor"], run)
    assert stale.value.reason_code == "MAPPING_APPROVAL_STALE"
    assert db_session.query(FinalGrade).count() == 0


def test_finalization_rejects_non_submitted_status_and_missing_explicit_runs(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version)

    with pytest.raises(GradeAggregationWorkflowError) as missing_run:
        finalize(db_session, objective_records, users["instructor"])
    assert missing_run.value.reason_code == "RUN_SELECTION_INVALID"

    objective_records.submission.status = "FAILED"
    db_session.commit()
    with pytest.raises(GradeAggregationWorkflowError) as wrong_status:
        finalize(db_session, objective_records, users["instructor"], run)
    assert wrong_status.value.reason_code == "SUBMISSION_STATUS_INELIGIBLE"
    assert db_session.query(FinalGrade).count() == 0


def test_finalization_requires_approved_mapping_and_explicit_current_runs(
    db_session, objective_records, users,
):
    with pytest.raises(GradeAggregationWorkflowError) as unapproved:
        finalize(db_session, objective_records, users["instructor"])
    assert unapproved.value.reason_code == "MAPPING_NOT_APPROVED"

    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(
        db_session, objective_records.assignment, [rubric], [test], users["instructor"],
    )
    run = add_objective_run(db_session, objective_records, approval.configuration_version)
    with pytest.raises(GradeAggregationWorkflowError) as missing_run:
        finalize(db_session, objective_records, users["instructor"])
    assert missing_run.value.reason_code == "RUN_SELECTION_INVALID"
    assert db_session.query(FinalGrade).count() == 0


def test_finalization_rejects_old_run_after_configuration_restore_and_reapproval(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    original_approval = approve(
        db_session, objective_records.assignment, [rubric], [test], users["instructor"],
    )
    old_run = add_objective_run(
        db_session, objective_records, original_approval.configuration_version,
    )

    update_rubric(
        db_session,
        db_session.get(Rubric, rubric.id),
        RubricUpdate(weight=99.00),
        actor=users["instructor"],
    )
    update_rubric(
        db_session,
        db_session.get(Rubric, rubric.id),
        RubricUpdate(weight=100.00),
        actor=users["instructor"],
    )
    current_approval = approve(
        db_session,
        objective_records.assignment,
        [db_session.get(Rubric, rubric.id)],
        [test],
        users["instructor"],
    )

    with pytest.raises(GradeAggregationWorkflowError) as stale:
        finalize(db_session, objective_records, users["instructor"], old_run)
    assert current_approval.configuration_version > old_run.configuration_version
    assert stale.value.reason_code == "OBJECTIVE_RUN_STALE"
    assert db_session.query(FinalGrade).count() == 0


def test_finalization_rejects_operational_and_phase10_insufficient_evidence(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    failed = add_objective_run(
        db_session, objective_records, approval.configuration_version,
        passed=0, status=RunStatus.INCOMPLETE,
    )
    with pytest.raises(GradeAggregationWorkflowError) as operational:
        finalize(db_session, objective_records, users["instructor"], failed)
    assert operational.value.reason_code == "PHASE10_OPERATIONAL_FAILURE"

    rubric.evaluation_type = EvaluationType.LLM
    db_session.commit()
    llm_rubrics = [rubric]
    llm_approval = approve(
        db_session, objective_records.assignment, llm_rubrics, [], users["instructor"],
    )
    llm = add_llm_run(
        db_session, objective_records, llm_rubrics, llm_approval.configuration_version,
        {llm_rubrics[0].id: "9.00"}, evidence_sufficient=False,
    )
    with pytest.raises(GradeAggregationWorkflowError) as insufficient:
        finalize(db_session, objective_records, users["instructor"], llm=llm)
    assert insufficient.value.reason_code == "PHASE10_EVIDENCE_INSUFFICIENT"
    assert db_session.query(FinalGrade).count() == 0


@pytest.mark.parametrize(
    ("outcome", "expected_reason"),
    [
        (None, "APPLICABLE_REVIEW_NOT_RESOLVED"),
        (HumanReviewOutcome.EVIDENCE_INSUFFICIENT, "APPLICABLE_REVIEW_ADVERSE"),
        (HumanReviewOutcome.INCONCLUSIVE, "APPLICABLE_REVIEW_ADVERSE"),
    ],
)
def test_finalization_rejects_unresolved_and_adverse_human_reviews(
    db_session, objective_records, users, outcome, expected_reason,
):
    rubrics, _approval, objective, llm = prepare_combined(
        db_session, objective_records, users,
    )
    add_review_case(db_session, objective_records, llm, rubrics[1], users, outcome)

    with pytest.raises(GradeAggregationWorkflowError) as blocked:
        finalize(db_session, objective_records, users["instructor"], objective, llm)
    assert blocked.value.reason_code == expected_reason
    assert db_session.query(FinalGrade).count() == 0


def test_resolved_sufficient_review_is_audit_only_and_does_not_change_numeric_grade(
    db_session, objective_records, users,
):
    rubrics, _approval, objective, llm = prepare_combined(
        db_session, objective_records, users,
    )
    add_review_case(
        db_session,
        objective_records,
        llm,
        rubrics[1],
        users,
        HumanReviewOutcome.EVIDENCE_SUFFICIENT,
    )

    grade = finalize(db_session, objective_records, users["instructor"], objective, llm)

    assert grade.final_percentage == Decimal("68.00")
    assert grade.human_review_snapshot["applicable_reviews"][0]["outcome"] == "EVIDENCE_SUFFICIENT"
    assert "rationale" not in grade.human_review_snapshot["applicable_reviews"][0]


def test_finalization_persistence_failure_rolls_back_grade_and_audit_atomically(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version)

    def reject_grade_insert(session, _flush_context, _instances):
        if any(isinstance(item, FinalGrade) for item in session.new):
            raise IntegrityError("synthetic persistence failure", {}, RuntimeError("test"))

    event.listen(db_session, "before_flush", reject_grade_insert)
    try:
        with pytest.raises(FinalGradeWorkflowError) as failed:
            finalize(db_session, objective_records, users["instructor"], run)
    finally:
        event.remove(db_session, "before_flush", reject_grade_insert)

    assert failed.value.reason_code == "FINAL_GRADE_CONFLICT"
    assert db_session.query(FinalGrade).count() == 0


def test_final_grade_orm_mutation_is_rejected(
    db_session, objective_records, users,
):
    test = objective_records.add_test("a", "a")
    (rubric,) = add_rubrics(db_session, objective_records.assignment, [
        ("Correctness", EvaluationType.TEST, "100.00", "10.00"),
    ])
    approval = approve(db_session, objective_records.assignment, [rubric], [test], users["instructor"])
    run = add_objective_run(db_session, objective_records, approval.configuration_version)
    grade = finalize(db_session, objective_records, users["instructor"], run)

    grade.final_percentage = Decimal("1.00")
    with pytest.raises(ValueError, match="immutable"):
        db_session.flush()
    db_session.rollback()
    assert db_session.query(FinalGrade).filter_by(id=grade.id).one().final_percentage == Decimal("100.00")


def test_final_grade_request_rejects_client_supplied_score_and_review_override():
    from pydantic import ValidationError
    from app.schemas.final_grade import FinalGradeFinalizeRequest

    with pytest.raises(ValidationError):
        FinalGradeFinalizeRequest.model_validate({
            "objective_run_id": str(uuid4()),
            "final_percentage": "99.99",
            "human_review_outcome": "EVIDENCE_SUFFICIENT",
        })
