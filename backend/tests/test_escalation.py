"""Synthetic Phase 11A routing tests; no review records or grades are written."""

from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import event, select

from app.reliability.evidence import (
    DECISION_CONTRACT_VERSION,
    DecisionOutcome,
    EvidenceDecision,
    EvidenceSource,
    LLMCriterionEvidence,
    ObjectiveTestEvidence,
    SourceDecision,
    SourceRunEvidence,
    assess_evidence,
)
from app.reliability.evidence_integration import (
    PersistedEvidenceAssessment,
    assess_persisted_evidence,
)
from app.reliability.escalation import (
    ESCALATION_CONTRACT_VERSION,
    EscalationAction,
    EscalationDecision,
    recommend_escalation,
)


def persisted(
    *,
    required_sources,
    evidence_by_source,
    run_ids,
    selection_reason_codes=(),
):
    decision = assess_evidence(
        required_sources=required_sources,
        evidence_by_source=evidence_by_source,
    )
    return PersistedEvidenceAssessment(
        decision=decision,
        selected_run_ids=tuple(
            (source, run_ids.get(source))
            for source in sorted(
                (EvidenceSource(value) for value in required_sources),
                key=lambda item: item.value,
            )
        ),
        selection_reason_codes=selection_reason_codes,
    )


def objective(status="COMPLETED"):
    return SourceRunEvidence(
        source=EvidenceSource.OBJECTIVE,
        run_status=status,
        expected_item_ids=("test-1",),
        objective_tests=(
            (ObjectiveTestEvidence("test-1", "PASSED"),)
            if status == "COMPLETED"
            else ()
        ),
    )


def insufficient_llm():
    return SourceRunEvidence(
        source=EvidenceSource.LLM,
        run_status="COMPLETED",
        expected_item_ids=("criterion-1",),
        llm_criteria=(LLMCriterionEvidence("criterion-1", False, True),),
    )


def test_sufficient_evidence_requires_no_escalation_but_does_not_authorize_grading():
    assessment = persisted(
        required_sources=("OBJECTIVE",),
        evidence_by_source={"OBJECTIVE": objective()},
        run_ids={EvidenceSource.OBJECTIVE: uuid4()},
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.action == EscalationAction.NO_ESCALATION
    assert result.reason_codes[-1] == "NO_ESCALATION_REQUIRED"
    assert not hasattr(result, "final_grade")
    assert not hasattr(result, "grade_release_authorized")


def test_missing_required_run_routes_to_grading_work_not_human_review():
    assessment = persisted(
        required_sources=("OBJECTIVE",),
        evidence_by_source={},
        run_ids={EvidenceSource.OBJECTIVE: None},
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.action == EscalationAction.GRADING_WORK_REQUIRED
    assert "REQUIRED_SOURCE_MISSING" in result.reason_codes
    assert result.action != EscalationAction.HUMAN_REVIEW_CANDIDATE


@pytest.mark.parametrize("status", ["QUEUED", "RUNNING"])
def test_queued_or_running_grading_waits_without_human_review(status):
    run_id = uuid4()
    assessment = persisted(
        required_sources=("OBJECTIVE",),
        evidence_by_source={"OBJECTIVE": objective(status)},
        run_ids={EvidenceSource.OBJECTIVE: run_id},
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.action == EscalationAction.WAIT_FOR_GRADING
    assert "RUN_NOT_COMPLETE" in result.reason_codes
    assert result.selected_run_ids == ((EvidenceSource.OBJECTIVE, run_id),)


def test_completed_insufficient_required_criterion_is_a_review_candidate():
    run_id = uuid4()
    assessment = persisted(
        required_sources=("LLM",),
        evidence_by_source={"LLM": insufficient_llm()},
        run_ids={EvidenceSource.LLM: run_id},
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.action == EscalationAction.HUMAN_REVIEW_CANDIDATE
    assert "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT" in result.reason_codes
    assert "LLM_CRITERION_EVIDENCE_INSUFFICIENT" in result.reason_codes
    assert result.selected_run_ids == ((EvidenceSource.LLM, run_id),)


def test_operational_failure_routes_to_technical_intervention_without_retry():
    assessment = persisted(
        required_sources=("LLM",),
        evidence_by_source={
            "LLM": SourceRunEvidence(
                source="LLM",
                run_status="FAILED",
                failure_category="PROVIDER_TIMEOUT",
                expected_item_ids=("criterion-1",),
            ),
        },
        run_ids={EvidenceSource.LLM: uuid4()},
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.action == EscalationAction.TECHNICAL_INTERVENTION
    assert "LLM_PROVIDER_TIMEOUT_FAILURE" in result.reason_codes
    assert "TECHNICAL_RECOVERY_REQUIRED" in result.reason_codes
    assert not hasattr(result, "retry")


def test_pending_source_takes_precedence_over_completed_criterion_issue():
    objective_id, llm_id = uuid4(), uuid4()
    assessment = persisted(
        required_sources=("OBJECTIVE", "LLM"),
        evidence_by_source={
            "OBJECTIVE": objective("RUNNING"),
            "LLM": insufficient_llm(),
        },
        run_ids={
            EvidenceSource.OBJECTIVE: objective_id,
            EvidenceSource.LLM: llm_id,
        },
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.evidence_outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert result.action == EscalationAction.WAIT_FOR_GRADING
    assert "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT" in result.reason_codes
    assert result.selected_run_ids == (
        (EvidenceSource.LLM, llm_id),
        (EvidenceSource.OBJECTIVE, objective_id),
    )


def test_operational_failure_takes_precedence_in_mixed_source_outcomes():
    objective_id, llm_id = uuid4(), uuid4()
    assessment = persisted(
        required_sources=("OBJECTIVE", "LLM"),
        evidence_by_source={
            "OBJECTIVE": objective("RUNNING"),
            "LLM": SourceRunEvidence(
                source="LLM",
                run_status="FAILED",
                failure_category="PROVIDER_TIMEOUT",
                expected_item_ids=("criterion-1",),
            ),
        },
        run_ids={
            EvidenceSource.OBJECTIVE: objective_id,
            EvidenceSource.LLM: llm_id,
        },
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.evidence_outcome == DecisionOutcome.OPERATIONAL_FAILURE
    assert result.action == EscalationAction.TECHNICAL_INTERVENTION
    assert "RUN_NOT_COMPLETE" in result.reason_codes
    assert "LLM_PROVIDER_TIMEOUT_FAILURE" in result.reason_codes


def test_run_selection_ambiguity_requires_explicit_selection():
    assessment = persisted(
        required_sources=("OBJECTIVE",),
        evidence_by_source={},
        run_ids={EvidenceSource.OBJECTIVE: None},
        selection_reason_codes=("OBJECTIVE_RUN_SELECTION_AMBIGUOUS",),
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.action == EscalationAction.RUN_SELECTION_REQUIRED
    assert "OBJECTIVE_RUN_SELECTION_AMBIGUOUS" in result.reason_codes


def test_terminal_insufficiency_without_an_approved_route_fails_closed():
    decision = EvidenceDecision(
        contract_version=DECISION_CONTRACT_VERSION,
        outcome=DecisionOutcome.INSUFFICIENT_EVIDENCE,
        reason_codes=("RUN_CANCELLED_OR_INTERRUPTED",),
        source_decisions=(
            SourceDecision(
                source=EvidenceSource.OBJECTIVE,
                outcome=DecisionOutcome.INSUFFICIENT_EVIDENCE,
                reason_codes=("RUN_CANCELLED_OR_INTERRUPTED",),
            ),
        ),
        criterion_insufficiencies=(),
    )
    assessment = PersistedEvidenceAssessment(
        decision=decision,
        selected_run_ids=((EvidenceSource.OBJECTIVE, uuid4()),),
    )

    result = recommend_escalation(assessment, assessment_is_current=True)

    assert result.action == EscalationAction.CLASSIFICATION_REQUIRED
    assert "INSUFFICIENCY_REQUIRES_CLASSIFICATION" in result.reason_codes


def test_reserved_conflicting_outcome_is_rejected():
    decision = EvidenceDecision(
        contract_version=DECISION_CONTRACT_VERSION,
        outcome=DecisionOutcome.CONFLICTING_EVIDENCE,
        reason_codes=(),
        source_decisions=(
            SourceDecision(
                source=EvidenceSource.OBJECTIVE,
                outcome=DecisionOutcome.CONFLICTING_EVIDENCE,
            ),
        ),
        criterion_insufficiencies=(),
    )
    assessment = PersistedEvidenceAssessment(
        decision=decision,
        selected_run_ids=((EvidenceSource.OBJECTIVE, uuid4()),),
    )

    with pytest.raises(ValueError, match="reserved and unsupported"):
        recommend_escalation(assessment, assessment_is_current=True)


def test_stale_and_malformed_assessments_fail_closed():
    valid = persisted(
        required_sources=("OBJECTIVE",),
        evidence_by_source={"OBJECTIVE": objective()},
        run_ids={EvidenceSource.OBJECTIVE: uuid4()},
    )

    stale = recommend_escalation(valid, assessment_is_current=False)
    assert stale.action == EscalationAction.REASSESS_REQUIRED
    assert "ASSESSMENT_NOT_CURRENT" in stale.reason_codes

    with pytest.raises(ValueError, match="contract version"):
        recommend_escalation(
            replace(valid, decision=replace(valid.decision, contract_version="future")),
            assessment_is_current=True,
        )
    with pytest.raises(ValueError, match="assessment_is_current"):
        recommend_escalation(valid, assessment_is_current=1)
    with pytest.raises(ValueError, match="selected run identities"):
        recommend_escalation(
            replace(valid, selected_run_ids=((EvidenceSource.LLM, uuid4()),)),
            assessment_is_current=True,
        )


def test_reason_codes_and_run_identities_are_preserved_deterministically():
    run_id = uuid4()
    assessment = persisted(
        required_sources=("LLM",),
        evidence_by_source={"LLM": insufficient_llm()},
        run_ids={EvidenceSource.LLM: run_id},
    )
    original_decision = assessment.decision

    first = recommend_escalation(assessment, assessment_is_current=True)
    second = recommend_escalation(assessment, assessment_is_current=True)

    assert isinstance(first, EscalationDecision)
    assert first == second
    assert first.contract_version == ESCALATION_CONTRACT_VERSION
    assert first.selected_run_ids == assessment.selected_run_ids
    assert all(code in first.reason_codes for code in original_decision.reason_codes)
    assert assessment.decision is original_decision


def test_phase10b_plus_phase11a_performs_no_database_mutations(
    db_session, objective_records,
):
    statements = []

    def record_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
        operation = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else ""
        if operation in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            statements.append(operation)

    event.listen(db_session.get_bind(), "before_cursor_execute", record_statement)
    try:
        assessment = assess_persisted_evidence(
            db_session,
            submission_id=objective_records.submission.id,
            required_sources=("OBJECTIVE",),
            required_criteria=(),
        )
        result = recommend_escalation(assessment, assessment_is_current=True)
    finally:
        event.remove(db_session.get_bind(), "before_cursor_execute", record_statement)

    assert result.action == EscalationAction.GRADING_WORK_REQUIRED
    assert statements == []
    assert objective_records.submission.status == "SUBMITTED"
    assert not hasattr(result, "grade")
    assert not hasattr(result, "release")
