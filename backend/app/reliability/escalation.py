"""Pure Phase 11A routing recommendations for Phase 10 assessments."""

from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from app.reliability.evidence_integration import PersistedEvidenceAssessment
from app.reliability.evidence import (
    CriterionInsufficiency,
    DECISION_CONTRACT_VERSION,
    DecisionOutcome,
    EvidenceDecision,
    EvidenceSource,
    SourceDecision,
)


ESCALATION_CONTRACT_VERSION = "human-escalation-11a-v1"


class EscalationAction(str, Enum):
    NO_ESCALATION = "NO_ESCALATION"
    GRADING_WORK_REQUIRED = "GRADING_WORK_REQUIRED"
    WAIT_FOR_GRADING = "WAIT_FOR_GRADING"
    RUN_SELECTION_REQUIRED = "RUN_SELECTION_REQUIRED"
    HUMAN_REVIEW_CANDIDATE = "HUMAN_REVIEW_CANDIDATE"
    TECHNICAL_INTERVENTION = "TECHNICAL_INTERVENTION"
    CLASSIFICATION_REQUIRED = "CLASSIFICATION_REQUIRED"
    REASSESS_REQUIRED = "REASSESS_REQUIRED"


@dataclass(frozen=True)
class EscalationDecision:
    contract_version: str
    action: EscalationAction
    evidence_outcome: DecisionOutcome
    reason_codes: tuple[str, ...]
    selected_run_ids: tuple[tuple[EvidenceSource, UUID | None], ...]


_PHASE10_REASON_CODES = {
    "REQUIRED_SOURCE_MISSING",
    "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT",
    "OPERATIONAL_FAILURE",
    "RESPONSE_VALIDATION_FAILURE",
    "SOURCE_NOT_GRADEABLE",
    "RUN_CANCELLED_OR_INTERRUPTED",
    "RUN_NOT_COMPLETE",
    "UNMAPPED_FAILURE_CATEGORY",
    "RUN_INCOMPLETE",
    "OBJECTIVE_INFRASTRUCTURE_FAILURE",
    "OBJECTIVE_CAPACITY_FAILURE",
    "OBJECTIVE_PERSISTENCE_FAILURE",
    "LLM_PROVIDER_AUTHENTICATION_FAILURE",
    "LLM_PROVIDER_TIMEOUT_FAILURE",
    "LLM_PROVIDER_RATE_LIMIT_FAILURE",
    "LLM_PROVIDER_UNAVAILABLE_FAILURE",
    "LLM_PERSISTENCE_FAILURE",
    "LLM_CRITERION_EVIDENCE_INSUFFICIENT",
}
_SELECTION_REASON_CODES = {
    f"{source.value}_RUN_ID_REQUIRED" for source in EvidenceSource
} | {
    f"{source.value}_RUN_SELECTION_AMBIGUOUS" for source in EvidenceSource
}
_RECOMMENDATION_REASON_CODES = {
    EscalationAction.NO_ESCALATION: "NO_ESCALATION_REQUIRED",
    EscalationAction.GRADING_WORK_REQUIRED: "REQUIRED_GRADING_WORK_MISSING",
    EscalationAction.WAIT_FOR_GRADING: "GRADING_WORK_PENDING",
    EscalationAction.RUN_SELECTION_REQUIRED: "EXPLICIT_GRADING_RUN_SELECTION_REQUIRED",
    EscalationAction.HUMAN_REVIEW_CANDIDATE: "COMPLETED_REQUIRED_EVIDENCE_INSUFFICIENT",
    EscalationAction.TECHNICAL_INTERVENTION: "TECHNICAL_RECOVERY_REQUIRED",
    EscalationAction.CLASSIFICATION_REQUIRED: "INSUFFICIENCY_REQUIRES_CLASSIFICATION",
    EscalationAction.REASSESS_REQUIRED: "ASSESSMENT_NOT_CURRENT",
}
_NON_HUMAN_INSUFFICIENCY_CODES = {
    "REQUIRED_SOURCE_MISSING",
    "SOURCE_NOT_GRADEABLE",
    "RUN_CANCELLED_OR_INTERRUPTED",
    "RUN_NOT_COMPLETE",
    "UNMAPPED_FAILURE_CATEGORY",
    "RESPONSE_VALIDATION_FAILURE",
    "RUN_INCOMPLETE",
}


def _validate_assessment(assessment: PersistedEvidenceAssessment) -> tuple[str, ...]:
    if not isinstance(assessment, PersistedEvidenceAssessment):
        raise ValueError("assessment must be a Phase 10B PersistedEvidenceAssessment")
    decision = assessment.decision
    if not isinstance(decision, EvidenceDecision):
        raise ValueError("assessment decision is malformed")
    if decision.contract_version != DECISION_CONTRACT_VERSION:
        raise ValueError("Unsupported Phase 10 decision contract version")
    if not isinstance(decision.outcome, DecisionOutcome):
        raise ValueError("Unsupported Phase 10 outcome")
    if decision.outcome == DecisionOutcome.CONFLICTING_EVIDENCE:
        raise ValueError("CONFLICTING_EVIDENCE is reserved and unsupported")
    if not isinstance(decision.source_decisions, tuple) or not decision.source_decisions:
        raise ValueError("assessment must contain source decisions")
    if not isinstance(decision.criterion_insufficiencies, tuple):
        raise ValueError("assessment criterion details are malformed")
    if not isinstance(decision.reason_codes, tuple):
        raise ValueError("assessment reason codes are malformed")
    if not isinstance(assessment.selected_run_ids, tuple):
        raise ValueError("selected run identities are malformed")
    if not isinstance(assessment.selection_reason_codes, tuple):
        raise ValueError("run-selection reason codes are malformed")

    source_decisions = {}
    source_reasons = []
    for item in decision.source_decisions:
        if not isinstance(item, SourceDecision):
            raise ValueError("assessment contains a malformed source decision")
        if not isinstance(item.source, EvidenceSource) or not isinstance(item.outcome, DecisionOutcome):
            raise ValueError("assessment contains an unsupported source decision")
        if item.outcome == DecisionOutcome.CONFLICTING_EVIDENCE:
            raise ValueError("CONFLICTING_EVIDENCE is reserved and unsupported")
        if item.source in source_decisions:
            raise ValueError("assessment contains duplicate source decisions")
        if not isinstance(item.reason_codes, tuple) or any(
            not isinstance(code, str) or code not in _PHASE10_REASON_CODES
            for code in item.reason_codes
        ):
            raise ValueError("assessment contains unsupported reason codes")
        if item.outcome == DecisionOutcome.SUFFICIENT_EVIDENCE and item.reason_codes:
            raise ValueError("A sufficient source cannot contain failure reason codes")
        if item.outcome != DecisionOutcome.SUFFICIENT_EVIDENCE and not item.reason_codes:
            raise ValueError("An insufficient source must explain its outcome")
        if item.outcome == DecisionOutcome.OPERATIONAL_FAILURE and (
            "OPERATIONAL_FAILURE" not in item.reason_codes
            or not isinstance(item.failure_category, str)
            or f"{item.source.value}_{item.failure_category}_FAILURE" not in item.reason_codes
        ):
            raise ValueError("Operational failure is missing its Phase 10 category reason")
        if (
            item.outcome != DecisionOutcome.OPERATIONAL_FAILURE
            and "OPERATIONAL_FAILURE" in item.reason_codes
        ):
            raise ValueError("Non-operational source contains an operational-failure reason")
        if (
            "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT" in item.reason_codes
            and item.source != EvidenceSource.LLM
        ):
            raise ValueError("Criterion insufficiency reason is attached to a non-LLM source")
        source_decisions[item.source] = item
        source_reasons.extend(item.reason_codes)

    expected_reasons = tuple(dict.fromkeys(source_reasons))
    if decision.reason_codes != expected_reasons:
        raise ValueError("Assessment reason codes do not match its source decisions")

    selected_sources = set()
    selected_by_source = {}
    for selection in assessment.selected_run_ids:
        if not isinstance(selection, tuple) or len(selection) != 2:
            raise ValueError("selected run identity is malformed")
        source, run_id = selection
        if not isinstance(source, EvidenceSource) or (run_id is not None and not isinstance(run_id, UUID)):
            raise ValueError("selected run identity is unsupported")
        if source in selected_sources:
            raise ValueError("assessment contains duplicate selected sources")
        selected_sources.add(source)
        selected_by_source[source] = run_id
    if selected_sources != set(source_decisions):
        raise ValueError("selected run identities do not match assessed sources")

    for source, source_decision in source_decisions.items():
        run_id = selected_by_source[source]
        missing_code = "REQUIRED_SOURCE_MISSING" in source_decision.reason_codes
        if run_id is None and (
            source_decision.outcome != DecisionOutcome.INSUFFICIENT_EVIDENCE or not missing_code
        ):
            raise ValueError("Missing selected run is inconsistent with its Phase 10 decision")
        if run_id is not None and missing_code:
            raise ValueError("Selected run conflicts with a missing-source decision")

    if (
        len(set(assessment.selection_reason_codes)) != len(assessment.selection_reason_codes)
        or any(
            not isinstance(code, str) or code not in _SELECTION_REASON_CODES
            for code in assessment.selection_reason_codes
        )
    ):
        raise ValueError("assessment contains unsupported run-selection reason codes")
    for code in assessment.selection_reason_codes:
        source_text = code.split("_RUN_", 1)[0]
        source = EvidenceSource(source_text)
        if source not in selected_by_source or selected_by_source[source] is not None:
            raise ValueError("run-selection reason does not match a missing run identity")

    criterion_reason_codes = []
    for item in decision.criterion_insufficiencies:
        if (
            not isinstance(item, CriterionInsufficiency)
            or not isinstance(item.source, EvidenceSource)
            or item.source != EvidenceSource.LLM
            or type(item.required) is not bool
            or not isinstance(item.reason_code, str)
            or item.reason_code != "LLM_CRITERION_EVIDENCE_INSUFFICIENT"
            or not isinstance(item.criterion_id, (UUID, str))
            or isinstance(item.criterion_id, str) and not item.criterion_id.strip()
        ):
            raise ValueError("assessment contains malformed criterion insufficiency")
        criterion_reason_codes.append(item.reason_code)

    has_required_criterion_issue = any(
        item.required for item in decision.criterion_insufficiencies
    )
    llm_decision = source_decisions.get(EvidenceSource.LLM)
    if has_required_criterion_issue and (
        llm_decision is None
        or "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT" not in llm_decision.reason_codes
    ):
        raise ValueError("Required criterion detail conflicts with source decision")
    if llm_decision and (
        "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT" in llm_decision.reason_codes
    ) != has_required_criterion_issue:
        raise ValueError("Required criterion source reason is inconsistent")

    outcomes = [item.outcome for item in source_decisions.values()]
    aggregate = (
        DecisionOutcome.OPERATIONAL_FAILURE
        if DecisionOutcome.OPERATIONAL_FAILURE in outcomes
        else DecisionOutcome.INSUFFICIENT_EVIDENCE
        if DecisionOutcome.INSUFFICIENT_EVIDENCE in outcomes
        else DecisionOutcome.SUFFICIENT_EVIDENCE
    )
    if decision.outcome != aggregate:
        raise ValueError("Assessment outcome conflicts with its source decisions")

    combined_codes = tuple(dict.fromkeys(
        (*decision.reason_codes, *criterion_reason_codes, *assessment.selection_reason_codes)
    ))
    if any(code not in _PHASE10_REASON_CODES | _SELECTION_REASON_CODES for code in combined_codes):
        raise ValueError("assessment contains unsupported reason codes")
    return combined_codes


def recommend_escalation(
    assessment: PersistedEvidenceAssessment,
    *,
    assessment_is_current: bool,
) -> EscalationDecision:
    """Return a recommendation only; never creates review or changes grades.

    The caller must freshly obtain and validate the Phase 10B assessment and
    explicitly attest that it is still current. Active/missing grading work
    takes precedence over a criterion-review candidate. Unclassified terminal
    insufficiency fails closed to ``CLASSIFICATION_REQUIRED``.
    """
    evidence_reason_codes = _validate_assessment(assessment)
    if type(assessment_is_current) is not bool:
        raise ValueError("assessment_is_current must be an explicit boolean")

    outcome = assessment.decision.outcome
    if not assessment_is_current:
        action = EscalationAction.REASSESS_REQUIRED
    elif outcome == DecisionOutcome.SUFFICIENT_EVIDENCE:
        action = EscalationAction.NO_ESCALATION
    elif outcome == DecisionOutcome.OPERATIONAL_FAILURE:
        action = EscalationAction.TECHNICAL_INTERVENTION
    else:
        reasons = set(evidence_reason_codes)
        if assessment.selection_reason_codes:
            action = EscalationAction.RUN_SELECTION_REQUIRED
        elif "REQUIRED_SOURCE_MISSING" in reasons:
            action = EscalationAction.GRADING_WORK_REQUIRED
        elif "RUN_NOT_COMPLETE" in reasons:
            action = EscalationAction.WAIT_FOR_GRADING
        elif "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT" in reasons and not (
            reasons & _NON_HUMAN_INSUFFICIENCY_CODES
        ):
            action = EscalationAction.HUMAN_REVIEW_CANDIDATE
        else:
            action = EscalationAction.CLASSIFICATION_REQUIRED

    reason_codes = tuple(dict.fromkeys((
        *evidence_reason_codes,
        _RECOMMENDATION_REASON_CODES[action],
    )))
    return EscalationDecision(
        contract_version=ESCALATION_CONTRACT_VERSION,
        action=action,
        evidence_outcome=outcome,
        reason_codes=reason_codes,
        selected_run_ids=assessment.selected_run_ids,
    )
