"""Synthetic, database-independent tests for the Phase 12A calculation contract."""

from copy import deepcopy
from decimal import Decimal
from uuid import uuid4

import pytest

from app.enums import EvaluationType
from app.grading.aggregation import (
    AggregationReasonCode,
    GradeAggregationError,
    LLMGradeComponent,
    LLMCriterionScore,
    ObjectiveGradeComponent,
    RubricCriterion,
    SourceRubricMapping,
    calculate_grade_candidate,
)
from app.grading.enums import RunStatus
from app.reliability.evidence import (
    DecisionOutcome,
    EvidenceSource,
    LLMCriterionEvidence,
    ObjectiveTestEvidence,
    SourceRunEvidence,
    assess_evidence,
)
from app.reliability.human_review import HumanReviewOutcome


def criterion(
    criterion_id: str,
    evaluation_type: EvaluationType = EvaluationType.TEST,
    *,
    weight: Decimal = Decimal("100.00"),
    maximum: Decimal = Decimal("10.00"),
    scope: str | None = None,
) -> RubricCriterion:
    return RubricCriterion(
        criterion_id=criterion_id,
        evaluation_type=evaluation_type,
        weight=weight,
        max_marks=maximum,
        semantic_scope_ids=(scope or criterion_id + "-scope",),
    )


def mapping(source: EvidenceSource, *criterion_ids: str) -> SourceRubricMapping:
    return SourceRubricMapping(source=source, criterion_ids=criterion_ids)


def objective_component(
    *,
    passed: int = 1,
    failed: int = 1,
    total: int | None = None,
    percentage: Decimal | None = None,
    status: RunStatus | str = RunStatus.COMPLETED,
) -> ObjectiveGradeComponent:
    total = passed + failed if total is None else total
    if percentage is None and total > 0:
        percentage = (Decimal(passed) / Decimal(total) * Decimal("100")).quantize(Decimal("0.001"))
    return ObjectiveGradeComponent(
        run_id=uuid4(),
        status=status,
        total_tests=total,
        passed_tests=passed,
        failed_tests=failed,
        correctness_percentage=percentage if percentage is not None else Decimal("0"),
    )


def llm_component(
    rubric_criteria: tuple[RubricCriterion, ...],
    awards: dict[str, Decimal],
    *,
    percentage: Decimal | None = None,
    raw_score: Decimal | None = None,
    maximum_score: Decimal | None = None,
    evidence_sufficient: bool = True,
    status: str = "COMPLETED",
) -> LLMGradeComponent:
    llm_criteria = tuple(item for item in rubric_criteria if item.evaluation_type == EvaluationType.LLM)
    results = tuple(
        LLMCriterionScore(item.criterion_id, awards[str(item.criterion_id)], item.max_marks, evidence_sufficient)
        for item in llm_criteria
    )
    raw = sum((item.awarded_marks for item in results), Decimal("0")) if raw_score is None else raw_score
    maximum = sum((item.max_marks for item in results), Decimal("0")) if maximum_score is None else maximum_score
    if percentage is not None:
        score_percentage = percentage
    elif raw.is_finite() and maximum.is_finite() and maximum > 0:
        score_percentage = (raw / maximum * Decimal("100")).quantize(Decimal("0.0001"))
    else:
        score_percentage = Decimal("0")
    return LLMGradeComponent(
        run_id=uuid4(),
        status=status,
        validated_criterion_count=len(results),
        raw_score=raw,
        maximum_score=maximum,
        percentage=score_percentage,
        criteria=results,
    )


def evidence_decision(
    sources: tuple[EvidenceSource, ...],
    *,
    objective_total: int = 2,
    objective_passed: int = 1,
    objective_failure_category: str | None = None,
    llm_criterion_ids: tuple[str, ...] = (),
    llm_sufficient: bool = True,
    objective_status: str = "COMPLETED",
    llm_status: str = "COMPLETED",
):
    records = {}
    if EvidenceSource.OBJECTIVE in sources:
        outcomes = (
            ["PASSED"] * objective_passed
            + ["WRONG_ANSWER"] * (objective_total - objective_passed)
        )
        records[EvidenceSource.OBJECTIVE] = SourceRunEvidence(
            source=EvidenceSource.OBJECTIVE,
            run_status=objective_status,
            failure_category=objective_failure_category,
            expected_item_ids=tuple(f"test-{index}" for index in range(objective_total)),
            objective_tests=tuple(
                ObjectiveTestEvidence(f"test-{index}", outcome)
                for index, outcome in enumerate(outcomes)
            ),
        )
    if EvidenceSource.LLM in sources:
        records[EvidenceSource.LLM] = SourceRunEvidence(
            source=EvidenceSource.LLM,
            run_status=llm_status,
            expected_item_ids=llm_criterion_ids,
            llm_criteria=tuple(
                LLMCriterionEvidence(item, llm_sufficient, True)
                for item in llm_criterion_ids
            ),
        )
    return assess_evidence(required_sources=sources, evidence_by_source=records)


def calculate(
    rubric_criteria: tuple[RubricCriterion, ...],
    mappings: tuple[SourceRubricMapping, ...],
    *,
    objective: ObjectiveGradeComponent | None = None,
    llm: LLMGradeComponent | None = None,
    evidence=None,
    human_review_outcome=None,
):
    sources = tuple(item.source for item in mappings)
    if evidence is None:
        llm_ids = tuple(
            str(item.criterion_id)
            for item in rubric_criteria
            if item.evaluation_type == EvaluationType.LLM
        )
        evidence = evidence_decision(sources, llm_criterion_ids=llm_ids)
    return calculate_grade_candidate(
        rubric_criteria=rubric_criteria,
        source_mappings=mappings,
        evidence_decision=evidence,
        objective=objective,
        llm=llm,
        human_review_outcome=human_review_outcome,
    )


def test_objective_only_uses_equal_test_percentage_and_legitimate_zero():
    rubrics = (criterion("test-correctness"),)
    test_mapping = (mapping(EvidenceSource.OBJECTIVE, "test-correctness"),)

    partial = calculate(rubrics, test_mapping, objective=objective_component(passed=2, failed=1))
    assert partial.percentage == Decimal("66.67")
    assert partial.components[0].score_percentage == Decimal("66.667")

    zero = calculate(rubrics, test_mapping, objective=objective_component(passed=0, failed=3))
    assert zero.percentage == Decimal("0.00")


def test_objective_maximum_score_is_100():
    rubrics = (criterion("test-correctness"),)
    mappings = (mapping(EvidenceSource.OBJECTIVE, "test-correctness"),)
    result = calculate(rubrics, mappings, objective=objective_component(passed=4, failed=0))
    assert result.percentage == Decimal("100.00")


def test_llm_only_preserves_existing_unweighted_maximum_formula():
    rubrics = (
        criterion("llm-a", EvaluationType.LLM, weight=Decimal("90.00"), scope="readability"),
        criterion("llm-b", EvaluationType.LLM, weight=Decimal("10.00"), scope="naming"),
    )
    mappings = (mapping(EvidenceSource.LLM, "llm-a", "llm-b"),)
    llm = llm_component(rubrics, {"llm-a": Decimal("10.00"), "llm-b": Decimal("0.00")})
    result = calculate(rubrics, mappings, llm=llm)
    assert result.percentage == Decimal("50.00")
    assert result.components[0].rubric_weight == Decimal("100.00")


def test_combined_formula_uses_source_weight_totals_once():
    rubrics = (
        criterion("objective", EvaluationType.TEST, weight=Decimal("40.00"), scope="functional-correctness"),
        criterion("llm", EvaluationType.LLM, weight=Decimal("60.00"), scope="documentation-quality"),
    )
    mappings = (
        mapping(EvidenceSource.OBJECTIVE, "objective"),
        mapping(EvidenceSource.LLM, "llm"),
    )
    llm = llm_component(rubrics, {"llm": Decimal("8.00")})
    result = calculate(
        rubrics,
        mappings,
        objective=objective_component(passed=2, failed=1),
        llm=llm,
    )
    assert result.unrounded_percentage == Decimal("74.66680")
    assert result.percentage == Decimal("74.67")
    assert [item.rubric_weight for item in result.components] == [
        Decimal("40.00"), Decimal("60.00"),
    ]


def test_rounds_only_final_percentage_half_up():
    rubrics = (
        criterion("objective", EvaluationType.TEST, weight=Decimal("24.69"), scope="correctness"),
        criterion("llm", EvaluationType.LLM, weight=Decimal("75.31"), scope="style"),
    )
    mappings = (
        mapping(EvidenceSource.OBJECTIVE, "objective"),
        mapping(EvidenceSource.LLM, "llm"),
    )
    llm = llm_component(rubrics, {"llm": Decimal("0.00")})
    result = calculate(
        rubrics,
        mappings,
        objective=objective_component(passed=1, failed=1, percentage=Decimal("50.000")),
        llm=llm,
    )
    assert result.unrounded_percentage == Decimal("12.345000")
    assert result.percentage == Decimal("12.35")


def test_rejects_missing_component_and_unexpected_component():
    rubrics = (criterion("test-correctness"),)
    mappings = (mapping(EvidenceSource.OBJECTIVE, "test-correctness"),)
    with pytest.raises(GradeAggregationError) as missing:
        calculate(rubrics, mappings)
    assert missing.value.reason_code == AggregationReasonCode.MISSING_COMPONENT.value

    with pytest.raises(GradeAggregationError) as unexpected:
        calculate(
            rubrics,
            mappings,
            objective=objective_component(),
            llm=LLMGradeComponent(uuid4(), "COMPLETED", 1, Decimal("1.00"), Decimal("1.00"),
                                  Decimal("100.0000"), (LLMCriterionScore("extra", Decimal("1.00"), Decimal("1.00"), True),)),
        )
    assert unexpected.value.reason_code == AggregationReasonCode.UNEXPECTED_COMPONENT.value


def test_rejects_missing_duplicate_unknown_and_incompatible_mappings():
    base = (criterion("test-correctness"),)
    with pytest.raises(GradeAggregationError) as missing:
        calculate(
            base,
            (),
            evidence=evidence_decision((EvidenceSource.OBJECTIVE,)),
        )
    assert missing.value.reason_code == AggregationReasonCode.MISSING_CRITERION_MAPPING.value

    duplicate_rubric = (base[0], base[0])
    with pytest.raises(GradeAggregationError) as duplicate:
        calculate(duplicate_rubric, (mapping(EvidenceSource.OBJECTIVE, "test-correctness"),))
    assert duplicate.value.reason_code == AggregationReasonCode.DUPLICATE_CRITERION.value

    with pytest.raises(GradeAggregationError) as unknown:
        calculate(base, (mapping(EvidenceSource.OBJECTIVE, "unknown"),))
    assert unknown.value.reason_code == AggregationReasonCode.UNKNOWN_CRITERION.value

    with pytest.raises(GradeAggregationError) as incompatible:
        calculate(
            base,
            (mapping(EvidenceSource.LLM, "test-correctness"),),
            evidence=evidence_decision(
                (EvidenceSource.LLM,),
                llm_criterion_ids=("test-correctness",),
            ),
        )
    assert incompatible.value.reason_code == AggregationReasonCode.INCOMPATIBLE_CRITERION_MAPPING.value

    with pytest.raises(GradeAggregationError) as duplicate_mapping:
        calculate(
            (
                criterion("test-correctness", weight=Decimal("50.00")),
                criterion("test-edge", weight=Decimal("50.00"), scope="edge-case"),
            ),
            (mapping(EvidenceSource.OBJECTIVE, "test-correctness", "test-correctness", "test-edge"),),
        )
    assert duplicate_mapping.value.reason_code == AggregationReasonCode.DUPLICATE_CRITERION_MAPPING.value


def test_rejects_hybrid_and_semantic_overlap_even_when_types_differ():
    with pytest.raises(GradeAggregationError) as hybrid:
        calculate(
            (criterion("hybrid", EvaluationType.HYBRID),),
            (mapping(EvidenceSource.OBJECTIVE, "hybrid"),),
        )
    assert hybrid.value.reason_code == AggregationReasonCode.HYBRID_UNSUPPORTED.value

    rubrics = (
        criterion("test-a", EvaluationType.TEST, weight=Decimal("50.00"),
                  scope="algorithmic-correctness"),
        criterion("llm-b", EvaluationType.LLM, weight=Decimal("50.00"),
                  scope="algorithmic-correctness"),
    )
    with pytest.raises(GradeAggregationError) as overlap:
        calculate(
            rubrics,
            (mapping(EvidenceSource.OBJECTIVE, "test-a"), mapping(EvidenceSource.LLM, "llm-b")),
            objective=objective_component(),
            llm=llm_component(rubrics, {"llm-b": Decimal("5.00")}),
        )
    assert overlap.value.reason_code == AggregationReasonCode.OVERLAPPING_CRITERIA.value


@pytest.mark.parametrize(
    "weight",
    [Decimal("0.00"), Decimal("100.01"), Decimal("1.001"), Decimal("NaN"), Decimal("Infinity"), 10.0],
)
def test_rejects_invalid_weights(weight):
    rubrics = (criterion("test", weight=weight),)
    with pytest.raises(GradeAggregationError):
        calculate(rubrics, (mapping(EvidenceSource.OBJECTIVE, "test"),), objective=objective_component())


def test_rejects_rubric_weights_that_do_not_total_exactly_100():
    rubrics = (
        criterion("test-a", weight=Decimal("40.00")),
        criterion("test-b", weight=Decimal("59.99"), scope="edge-cases"),
    )
    with pytest.raises(GradeAggregationError) as caught:
        calculate(
            rubrics,
            (mapping(EvidenceSource.OBJECTIVE, "test-a", "test-b"),),
            objective=objective_component(),
        )
    assert caught.value.reason_code == AggregationReasonCode.WEIGHTS_MUST_TOTAL_100.value


@pytest.mark.parametrize(
    ("component", "expected_code"),
    [
        (objective_component(passed=2, failed=1, percentage=Decimal("66.67")),
         AggregationReasonCode.SCORE_SUMMARY_MISMATCH.value),
        (objective_component(passed=2, failed=1, percentage=Decimal("60.000")),
         AggregationReasonCode.SCORE_SUMMARY_MISMATCH.value),
        (objective_component(passed=1, failed=1, total=3),
         AggregationReasonCode.INVALID_OBJECTIVE_COUNTS.value),
        (objective_component(passed=1, failed=1, status=RunStatus.INCOMPLETE),
         AggregationReasonCode.COMPONENT_NOT_COMPLETED.value),
    ],
)
def test_rejects_invalid_objective_component_values(component, expected_code):
    rubrics = (criterion("test"),)
    mappings = (mapping(EvidenceSource.OBJECTIVE, "test"),)
    with pytest.raises(GradeAggregationError) as caught:
        calculate(rubrics, mappings, objective=component)
    assert caught.value.reason_code == expected_code


@pytest.mark.parametrize(
    "award",
    [Decimal("-0.01"), Decimal("10.01"), Decimal("NaN"), Decimal("Infinity"), Decimal("1.001")],
)
def test_rejects_invalid_llm_scores(award):
    rubrics = (criterion("llm", EvaluationType.LLM),)
    mappings = (mapping(EvidenceSource.LLM, "llm"),)
    llm = llm_component(rubrics, {"llm": award})
    with pytest.raises(GradeAggregationError):
        calculate(rubrics, mappings, llm=llm)


def test_rejects_missing_duplicate_unknown_and_inconsistent_llm_criteria():
    rubrics = (
        criterion("llm-a", EvaluationType.LLM, weight=Decimal("50.00"), scope="clarity"),
        criterion("llm-b", EvaluationType.LLM, weight=Decimal("50.00"), scope="structure"),
    )
    mappings = (mapping(EvidenceSource.LLM, "llm-a", "llm-b"),)
    complete = llm_component(rubrics, {"llm-a": Decimal("5.00"), "llm-b": Decimal("5.00")})

    with pytest.raises(GradeAggregationError) as missing:
        calculate(rubrics, mappings, llm=LLMGradeComponent(
            complete.run_id, complete.status, 1, Decimal("5.00"), Decimal("10.00"),
            Decimal("50.0000"), (complete.criteria[0],),
        ))
    assert missing.value.reason_code == AggregationReasonCode.MISSING_LLM_CRITERION.value

    duplicate_result = LLMCriterionScore("llm-a", Decimal("5.00"), Decimal("10.00"), True)
    duplicate = LLMGradeComponent(
        complete.run_id, complete.status, 2, Decimal("10.00"), Decimal("20.00"),
        Decimal("50.0000"), (duplicate_result, duplicate_result),
    )
    with pytest.raises(GradeAggregationError) as duplicate_error:
        calculate(rubrics, mappings, llm=duplicate)
    assert duplicate_error.value.reason_code == AggregationReasonCode.DUPLICATE_LLM_CRITERION.value

    unknown_result = LLMCriterionScore("unmapped", Decimal("5.00"), Decimal("10.00"), True)
    unknown = LLMGradeComponent(
        complete.run_id, complete.status, 2, Decimal("10.00"), Decimal("20.00"),
        Decimal("50.0000"), (complete.criteria[0], unknown_result),
    )
    with pytest.raises(GradeAggregationError) as unknown_error:
        calculate(rubrics, mappings, llm=unknown)
    assert unknown_error.value.reason_code == AggregationReasonCode.UNKNOWN_LLM_CRITERION.value

    inconsistent = LLMGradeComponent(
        complete.run_id, complete.status, 2, Decimal("9.00"), Decimal("20.00"),
        Decimal("45.0000"), complete.criteria,
    )
    with pytest.raises(GradeAggregationError) as mismatch:
        calculate(rubrics, mappings, llm=inconsistent)
    assert mismatch.value.reason_code == AggregationReasonCode.SCORE_SUMMARY_MISMATCH.value


@pytest.mark.parametrize(
    ("outcome", "expected_code"),
    [
        (DecisionOutcome.INSUFFICIENT_EVIDENCE, AggregationReasonCode.EVIDENCE_INSUFFICIENT.value),
        (DecisionOutcome.OPERATIONAL_FAILURE, AggregationReasonCode.OPERATIONAL_FAILURE.value),
    ],
)
def test_rejects_insufficient_or_operational_phase10_evidence(outcome, expected_code):
    rubrics = (criterion("test"),)
    mappings = (mapping(EvidenceSource.OBJECTIVE, "test"),)
    evidence = evidence_decision(
        (EvidenceSource.OBJECTIVE,),
        objective_total=1,
        objective_passed=0,
        objective_status="INCOMPLETE",
        objective_failure_category=(
            "INFRASTRUCTURE" if outcome == DecisionOutcome.OPERATIONAL_FAILURE else "INTERNAL_ERROR"
        ),
    )
    with pytest.raises(GradeAggregationError) as caught:
        calculate(rubrics, mappings, objective=objective_component(), evidence=evidence)
    assert caught.value.reason_code == expected_code


def test_rejects_insufficient_llm_criterion_even_if_numeric_score_exists():
    rubrics = (criterion("llm", EvaluationType.LLM),)
    mappings = (mapping(EvidenceSource.LLM, "llm"),)
    evidence = evidence_decision(
        (EvidenceSource.LLM,),
        llm_criterion_ids=("llm",),
        llm_sufficient=False,
    )
    llm = llm_component(rubrics, {"llm": Decimal("5.00")}, evidence_sufficient=False)
    with pytest.raises(GradeAggregationError) as caught:
        calculate(rubrics, mappings, llm=llm, evidence=evidence)
    assert caught.value.reason_code == AggregationReasonCode.EVIDENCE_INSUFFICIENT.value


@pytest.mark.parametrize("outcome", list(HumanReviewOutcome))
def test_human_review_outcomes_cannot_override_or_supply_numeric_marks(outcome):
    rubrics = (criterion("test"),)
    mappings = (mapping(EvidenceSource.OBJECTIVE, "test"),)
    with pytest.raises(GradeAggregationError) as caught:
        calculate(
            rubrics,
            mappings,
            objective=objective_component(),
            human_review_outcome=outcome,
        )
    assert caught.value.reason_code == AggregationReasonCode.HUMAN_REVIEW_NOT_NUMERIC.value


def test_rejects_evidence_decision_with_wrong_contract_or_missing_source():
    rubrics = (criterion("test"),)
    mappings = (mapping(EvidenceSource.OBJECTIVE, "test"),)
    evidence = evidence_decision((EvidenceSource.OBJECTIVE,))
    wrong_version = type(evidence)(
        "future-contract",
        evidence.outcome,
        evidence.reason_codes,
        evidence.source_decisions,
        evidence.criterion_insufficiencies,
    )
    with pytest.raises(GradeAggregationError) as version_error:
        calculate(rubrics, mappings, objective=objective_component(), evidence=wrong_version)
    assert version_error.value.reason_code == AggregationReasonCode.EVIDENCE_CONTRACT_INVALID.value

    missing_source = evidence_decision((EvidenceSource.LLM,), llm_criterion_ids=("other",))
    with pytest.raises(GradeAggregationError) as coverage_error:
        calculate(rubrics, mappings, objective=objective_component(), evidence=missing_source)
    assert coverage_error.value.reason_code == AggregationReasonCode.EVIDENCE_COVERAGE_MISMATCH.value


def test_result_is_deterministic_traceable_and_does_not_mutate_inputs():
    rubrics = (
        criterion("test", EvaluationType.TEST, weight=Decimal("40.00"), scope="functional"),
        criterion("llm", EvaluationType.LLM, weight=Decimal("60.00"), scope="readability"),
    )
    mappings = (
        mapping(EvidenceSource.OBJECTIVE, "test"),
        mapping(EvidenceSource.LLM, "llm"),
    )
    objective = objective_component(passed=2, failed=1)
    llm = llm_component(rubrics, {"llm": Decimal("8.00")})
    evidence = evidence_decision(
        (EvidenceSource.OBJECTIVE, EvidenceSource.LLM),
        llm_criterion_ids=("llm",),
    )
    before = deepcopy((rubrics, mappings, objective, llm, evidence))

    first = calculate_grade_candidate(
        rubric_criteria=rubrics,
        source_mappings=mappings,
        evidence_decision=evidence,
        objective=objective,
        llm=llm,
    )
    second = calculate_grade_candidate(
        rubric_criteria=rubrics,
        source_mappings=mappings,
        evidence_decision=evidence,
        objective=objective,
        llm=llm,
    )
    assert first == second
    assert first.reason_codes == (
        "PHASE10_SUFFICIENT_EVIDENCE",
        "OBJECTIVE_COMPONENT_INCLUDED",
        "LLM_COMPONENT_INCLUDED",
        "FINAL_PERCENTAGE_ROUNDED_2DP_HALF_UP",
    )
    assert (rubrics, mappings, objective, llm, evidence) == before


def test_calculation_has_no_submission_grade_or_status_side_effect(db_session, objective_records):
    rubrics = (criterion("test"),)
    mappings = (mapping(EvidenceSource.OBJECTIVE, "test"),)
    status_before = objective_records.submission.status
    result = calculate(rubrics, mappings, objective=objective_component())
    db_session.refresh(objective_records.submission)
    assert result.percentage == Decimal("50.00")
    assert objective_records.submission.status == status_before
    assert not hasattr(objective_records.submission, "final_grade")
