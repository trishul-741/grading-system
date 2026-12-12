from dataclasses import fields
from uuid import uuid4

import pytest

from app.reliability.evidence import (
    DECISION_CONTRACT_VERSION,
    DecisionOutcome,
    EvidenceSource,
    LLMCriterionEvidence,
    ObjectiveTestEvidence,
    SourceRunEvidence,
    assess_evidence,
)


def objective_run(
    *,
    status="COMPLETED",
    category=None,
    expected=("test-1",),
    tests=(ObjectiveTestEvidence("test-1", "PASSED"),),
):
    return SourceRunEvidence(
        source=EvidenceSource.OBJECTIVE,
        run_status=status,
        failure_category=category,
        expected_item_ids=expected,
        objective_tests=tests,
    )


def llm_run(
    *,
    status="COMPLETED",
    category=None,
    expected=("criterion-1",),
    criteria=(LLMCriterionEvidence("criterion-1", True, True),),
):
    return SourceRunEvidence(
        source=EvidenceSource.LLM,
        run_status=status,
        failure_category=category,
        expected_item_ids=expected,
        llm_criteria=criteria,
    )


def test_complete_objective_evidence_includes_completed_student_failure_outcomes():
    run = objective_run(tests=(
        ObjectiveTestEvidence("test-1", "PASSED"),
        ObjectiveTestEvidence("test-2", "WRONG_ANSWER"),
    ), expected=("test-1", "test-2"))

    decision = assess_evidence(
        required_sources=("OBJECTIVE",),
        evidence_by_source={"OBJECTIVE": run},
    )

    assert decision.outcome == DecisionOutcome.SUFFICIENT_EVIDENCE
    assert decision.contract_version == DECISION_CONTRACT_VERSION


def test_complete_llm_evidence_is_sufficient():
    decision = assess_evidence(
        required_sources=(EvidenceSource.LLM,),
        evidence_by_source={EvidenceSource.LLM: llm_run()},
    )

    assert decision.outcome == DecisionOutcome.SUFFICIENT_EVIDENCE


def test_uuid_snapshot_identifiers_match_existing_persistence_contract():
    test_id, criterion_id = uuid4(), uuid4()
    objective = objective_run(
        expected=(test_id,),
        tests=(ObjectiveTestEvidence(test_id, "PASSED"),),
    )
    llm = llm_run(
        expected=(criterion_id,),
        criteria=(LLMCriterionEvidence(criterion_id, True, True),),
    )

    decision = assess_evidence(
        required_sources=("OBJECTIVE", "LLM"),
        evidence_by_source={"OBJECTIVE": objective, "LLM": llm},
    )

    assert decision.outcome == DecisionOutcome.SUFFICIENT_EVIDENCE


def test_missing_required_source_is_insufficient_even_if_another_source_exists():
    decision = assess_evidence(
        required_sources=("OBJECTIVE", "LLM"),
        evidence_by_source={"OBJECTIVE": objective_run()},
    )

    assert decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    missing = next(item for item in decision.source_decisions if item.source == EvidenceSource.LLM)
    assert missing.reason_codes == ("REQUIRED_SOURCE_MISSING",)


def test_unrequired_source_does_not_affect_decision():
    decision = assess_evidence(
        required_sources=("OBJECTIVE",),
        evidence_by_source={
            "OBJECTIVE": objective_run(),
            "LLM": llm_run(status="FAILED", category="PROVIDER_TIMEOUT", criteria=()),
        },
    )

    assert decision.outcome == DecisionOutcome.SUFFICIENT_EVIDENCE
    assert len(decision.source_decisions) == 1


def test_empty_or_invalid_required_source_declaration_is_rejected():
    with pytest.raises(ValueError, match="must not be empty"):
        assess_evidence(required_sources=(), evidence_by_source={})
    with pytest.raises(ValueError, match="OBJECTIVE or LLM"):
        assess_evidence(required_sources=("HUMAN",), evidence_by_source={})


def test_incomplete_non_operational_run_fails_closed_as_insufficient():
    decision = assess_evidence(
        required_sources=("OBJECTIVE",),
        evidence_by_source={
            "OBJECTIVE": objective_run(status="INCOMPLETE", category="CONFIGURATION", tests=()),
        },
    )

    assert decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert decision.reason_codes == ("UNMAPPED_FAILURE_CATEGORY",)


@pytest.mark.parametrize(
    ("source", "record", "reason"),
    [
        ("OBJECTIVE", objective_run(status="INCOMPLETE", category="INFRASTRUCTURE", tests=()), "OBJECTIVE_INFRASTRUCTURE_FAILURE"),
        ("OBJECTIVE", objective_run(status="INCOMPLETE", category="CAPACITY", tests=()), "OBJECTIVE_CAPACITY_FAILURE"),
        ("OBJECTIVE", objective_run(status="INCOMPLETE", category="PERSISTENCE", tests=()), "OBJECTIVE_PERSISTENCE_FAILURE"),
        ("LLM", llm_run(status="FAILED", category="PROVIDER_TIMEOUT", criteria=()), "LLM_PROVIDER_TIMEOUT_FAILURE"),
        ("LLM", llm_run(status="FAILED", category="PROVIDER_RATE_LIMIT", criteria=()), "LLM_PROVIDER_RATE_LIMIT_FAILURE"),
        ("LLM", llm_run(status="FAILED", category="PROVIDER_UNAVAILABLE", criteria=()), "LLM_PROVIDER_UNAVAILABLE_FAILURE"),
        ("LLM", llm_run(status="FAILED", category="PROVIDER_AUTHENTICATION", criteria=()), "LLM_PROVIDER_AUTHENTICATION_FAILURE"),
        ("LLM", llm_run(status="FAILED", category="PERSISTENCE", criteria=()), "LLM_PERSISTENCE_FAILURE"),
    ],
)
def test_only_explicitly_mapped_operational_failures_are_classified(source, record, reason):
    decision = assess_evidence(
        required_sources=(source,),
        evidence_by_source={source: record},
    )

    assert decision.outcome == DecisionOutcome.OPERATIONAL_FAILURE
    assert reason in decision.reason_codes


def test_response_validation_failure_is_not_an_operational_failure():
    decision = assess_evidence(
        required_sources=("LLM",),
        evidence_by_source={
            "LLM": llm_run(status="FAILED", category="INVALID_RESPONSE", criteria=()),
        },
    )

    assert decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert decision.reason_codes == ("RESPONSE_VALIDATION_FAILURE",)


def test_generic_provider_error_is_known_but_not_guessed_to_be_operational():
    decision = assess_evidence(
        required_sources=("LLM",),
        evidence_by_source={
            "LLM": llm_run(status="FAILED", category="PROVIDER_ERROR", criteria=()),
        },
    )

    assert decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert decision.reason_codes == ("UNMAPPED_FAILURE_CATEGORY",)


@pytest.mark.parametrize(
    ("required", "outcome"),
    [(False, DecisionOutcome.SUFFICIENT_EVIDENCE),
     (True, DecisionOutcome.INSUFFICIENT_EVIDENCE)],
)
def test_llm_criterion_insufficiency_blocks_only_when_explicitly_required(required, outcome):
    decision = assess_evidence(
        required_sources=("LLM",),
        evidence_by_source={
            "LLM": llm_run(criteria=(
                LLMCriterionEvidence("criterion-1", False, required),
            )),
        },
    )

    assert decision.outcome == outcome
    assert len(decision.criterion_insufficiencies) == 1
    assert decision.criterion_insufficiencies[0].required is required


def test_unsupported_status_and_error_category_are_rejected():
    with pytest.raises(ValueError, match="Unsupported OBJECTIVE run status"):
        assess_evidence(
            required_sources=("OBJECTIVE",),
            evidence_by_source={"OBJECTIVE": objective_run(status="MYSTERY")},
        )
    with pytest.raises(ValueError, match="Unsupported LLM failure category"):
        assess_evidence(
            required_sources=("LLM",),
            evidence_by_source={"LLM": llm_run(status="FAILED", category="MADE_UP", criteria=())},
        )


def test_completed_runs_with_missing_or_duplicate_records_are_rejected():
    with pytest.raises(ValueError, match="every expected test result"):
        assess_evidence(
            required_sources=("OBJECTIVE",),
            evidence_by_source={"OBJECTIVE": objective_run(tests=())},
        )
    with pytest.raises(ValueError, match="Duplicate objective test evidence"):
        assess_evidence(
            required_sources=("OBJECTIVE",),
            evidence_by_source={
                "OBJECTIVE": objective_run(tests=(
                    ObjectiveTestEvidence("test-1", "PASSED"),
                    ObjectiveTestEvidence("test-1", "PASSED"),
                )),
            },
        )
    with pytest.raises(ValueError, match="unexpected test ID"):
        assess_evidence(
            required_sources=("OBJECTIVE",),
            evidence_by_source={
                "OBJECTIVE": objective_run(
                    tests=(ObjectiveTestEvidence("unexpected-test", "PASSED"),),
                ),
            },
        )


def test_malformed_criterion_flags_and_completed_llm_coverage_are_rejected():
    with pytest.raises(ValueError, match="must be booleans"):
        assess_evidence(
            required_sources=("LLM",),
            evidence_by_source={
                "LLM": llm_run(criteria=(LLMCriterionEvidence("criterion-1", 1, True),)),
            },
        )
    with pytest.raises(ValueError, match="every expected criterion result"):
        assess_evidence(
            required_sources=("LLM",),
            evidence_by_source={"LLM": llm_run(criteria=())},
        )


def test_repeated_execution_is_deterministic_and_does_not_mutate_inputs():
    tests = [ObjectiveTestEvidence("test-2", "WRONG_ANSWER"), ObjectiveTestEvidence("test-1", "PASSED")]
    expected = ["test-1", "test-2"]
    run = SourceRunEvidence(
        source="OBJECTIVE",
        run_status="COMPLETED",
        expected_item_ids=expected,
        objective_tests=tests,
    )
    evidence = {"OBJECTIVE": run}
    before_expected, before_tests = expected.copy(), tests.copy()

    first = assess_evidence(required_sources=["OBJECTIVE"], evidence_by_source=evidence)
    second = assess_evidence(required_sources=["OBJECTIVE"], evidence_by_source=evidence)

    assert first == second
    assert expected == before_expected
    assert tests == before_tests


def test_result_has_no_grade_confidence_or_conflict_calculation():
    decision = assess_evidence(
        required_sources=("OBJECTIVE",),
        evidence_by_source={"OBJECTIVE": objective_run()},
    )

    assert decision.outcome != DecisionOutcome.CONFLICTING_EVIDENCE
    assert not {"grade", "final_grade", "confidence"} & {field.name for field in fields(decision)}
    assert not {"score", "numeric_confidence"} & {field.name for field in fields(SourceRunEvidence)}
    with pytest.raises(TypeError):
        SourceRunEvidence(source="OBJECTIVE", run_status="COMPLETED", score=100)
