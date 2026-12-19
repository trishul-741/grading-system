"""Versioned, deterministic evidence sufficiency assessment (Phase 10A).

This module classifies only the explicitly required sources supplied by the
caller. It distinguishes missing/incomplete evidence from documented
infrastructure/provider failures and reports LLM criterion evidence
availability without treating it as confidence. Numeric disagreements are
not evaluated; ``CONFLICTING_EVIDENCE`` is reserved and never emitted.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from app.execution.models import ExecutionErrorCategory
from app.grading.enums import RunStatus, TestOutcome


DECISION_CONTRACT_VERSION = "evidence-sufficiency-10a-v1"
Identifier = str | UUID


class EvidenceSource(str, Enum):
    OBJECTIVE = "OBJECTIVE"
    LLM = "LLM"


class DecisionOutcome(str, Enum):
    SUFFICIENT_EVIDENCE = "SUFFICIENT_EVIDENCE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    OPERATIONAL_FAILURE = "OPERATIONAL_FAILURE"


@dataclass(frozen=True)
class ObjectiveTestEvidence:
    test_case_id: Identifier
    outcome: str


@dataclass(frozen=True)
class LLMCriterionEvidence:
    criterion_id: Identifier
    evidence_sufficient: bool
    required: bool


@dataclass(frozen=True)
class SourceRunEvidence:
    source: EvidenceSource | str
    run_status: str
    failure_category: str | None = None
    expected_item_ids: tuple[str, ...] = ()
    objective_tests: tuple[ObjectiveTestEvidence, ...] = ()
    llm_criteria: tuple[LLMCriterionEvidence, ...] = ()


@dataclass(frozen=True)
class CriterionInsufficiency:
    source: EvidenceSource
    criterion_id: Identifier
    required: bool
    reason_code: str = "LLM_CRITERION_EVIDENCE_INSUFFICIENT"


@dataclass(frozen=True)
class SourceDecision:
    source: EvidenceSource
    outcome: DecisionOutcome
    reason_codes: tuple[str, ...] = ()
    failure_category: str | None = None


@dataclass(frozen=True)
class EvidenceDecision:
    contract_version: str
    outcome: DecisionOutcome
    reason_codes: tuple[str, ...]
    source_decisions: tuple[SourceDecision, ...]
    criterion_insufficiencies: tuple[CriterionInsufficiency, ...]


_OBJECTIVE_STATUSES = {status.value for status in RunStatus}
_LLM_STATUSES = {"QUEUED", "RUNNING", "COMPLETED", "FAILED"}
_OBJECTIVE_OPERATIONAL_CATEGORIES = {"INFRASTRUCTURE", "CAPACITY", "PERSISTENCE"}
_LLM_OPERATIONAL_CATEGORIES = {
    "PROVIDER_AUTHENTICATION",
    "PROVIDER_TIMEOUT",
    "PROVIDER_RATE_LIMIT",
    "PROVIDER_UNAVAILABLE",
    "PERSISTENCE",
}

# These are worker-emitted categories, not an assertion that each is an
# operational failure. Categories outside the explicit mapping fail closed as
# insufficient evidence instead of being assigned guessed semantics.
_OBJECTIVE_RUN_CATEGORIES = {
    *(category.value for category in ExecutionErrorCategory),
    "PERSISTENCE",
    "CONFIGURATION",
    "INTERNAL_ERROR",
    "TEST_CONFIGURATION",
}
_LLM_RUN_CATEGORIES = {
    "PROVIDER_AUTHENTICATION",
    "PROVIDER_TIMEOUT",
    "PROVIDER_RATE_LIMIT",
    "PROVIDER_UNAVAILABLE",
    "PROVIDER_RESPONSE",
    "RESPONSE_TOO_LARGE",
    "PROVIDER_CONFIGURATION",
    "PROVIDER_ERROR",
    "PROVIDER_REQUEST",
    "PROVIDER_REFUSAL",
    "INCOMPLETE_RESPONSE",
    "OWNERSHIP_LOST",
    "CONFIGURATION",
    "SOURCE_CHANGED",
    "WORKER_INTERRUPTED",
    "INVALID_RESPONSE",
    "PERSISTENCE",
    "INTERNAL_ERROR",
    "EXPERIMENT_CANCELLED",
    "EXPERIMENT_CONFIGURATION",
    "INPUT_INVALID",
    "RUBRIC_CHANGED",
    "ASSIGNMENT_CHANGED",
}
_OBJECTIVE_STUDENT_FAILURES = {
    TestOutcome.WRONG_ANSWER.value,
    TestOutcome.COMPILE_ERROR.value,
    TestOutcome.RUNTIME_ERROR.value,
    TestOutcome.TIMEOUT.value,
    TestOutcome.MEMORY_LIMIT.value,
    TestOutcome.OUTPUT_LIMIT.value,
}
_OBJECTIVE_COMPLETED_OUTCOMES = {TestOutcome.PASSED.value, *_OBJECTIVE_STUDENT_FAILURES}


def _source(value: object, *, field: str) -> EvidenceSource:
    if isinstance(value, EvidenceSource):
        return value
    if isinstance(value, str):
        try:
            return EvidenceSource(value)
        except ValueError:
            pass
    raise ValueError(f"{field} must be OBJECTIVE or LLM")


def _is_identifier(value: object) -> bool:
    return isinstance(value, UUID) or isinstance(value, str) and bool(value.strip())


def _identifiers(values: object, *, field: str, allow_empty: bool = False) -> tuple[Identifier, ...]:
    if not isinstance(values, (tuple, list)):
        raise ValueError(f"{field} must be a tuple or list of identifiers")
    if not values and not allow_empty:
        raise ValueError(f"{field} must not be empty")
    if any(not _is_identifier(value) for value in values):
        raise ValueError(f"{field} identifiers must be non-empty strings or UUIDs")
    if len(values) != len(set(values)):
        raise ValueError(f"{field} identifiers must be unique")
    return tuple(values)


def _category(evidence: SourceRunEvidence, source: EvidenceSource) -> str | None:
    category = evidence.failure_category
    allowed = _OBJECTIVE_RUN_CATEGORIES if source == EvidenceSource.OBJECTIVE else _LLM_RUN_CATEGORIES
    if category is not None and (not isinstance(category, str) or category not in allowed):
        raise ValueError(f"Unsupported {source.value} failure category")
    return category


def _validate_objective(evidence: SourceRunEvidence, status: str, category: str | None) -> None:
    if evidence.llm_criteria:
        raise ValueError("OBJECTIVE evidence cannot contain LLM criteria")
    expected = _identifiers(
        evidence.expected_item_ids,
        field="expected objective test IDs",
        allow_empty=status == RunStatus.NOT_GRADEABLE.value,
    )
    results = evidence.objective_tests
    if not isinstance(results, (tuple, list)):
        raise ValueError("objective_tests must be a tuple or list")
    seen = set()
    for result in results:
        if not isinstance(result, ObjectiveTestEvidence):
            raise ValueError("Objective test records must be ObjectiveTestEvidence")
        if not _is_identifier(result.test_case_id):
            raise ValueError("Objective test IDs must be non-empty strings or UUIDs")
        if result.test_case_id in seen:
            raise ValueError("Duplicate objective test evidence")
        seen.add(result.test_case_id)
        if result.test_case_id not in expected:
            raise ValueError("Objective test evidence contains an unexpected test ID")
        if not isinstance(result.outcome, str) or result.outcome not in {
            outcome.value for outcome in TestOutcome
        }:
            raise ValueError("Unsupported objective test outcome")

    if status == RunStatus.COMPLETED.value:
        if category is not None:
            raise ValueError("A completed objective run cannot have a failure category")
        if not expected or seen != set(expected):
            raise ValueError("A completed objective run must contain every expected test result")
        if any(result.outcome not in _OBJECTIVE_COMPLETED_OUTCOMES for result in results):
            raise ValueError("A completed objective run contains a non-completed test outcome")
    elif status in {RunStatus.QUEUED.value, RunStatus.RUNNING.value}:
        if category is not None:
            raise ValueError("An active objective run cannot have a failure category")
        if status == RunStatus.QUEUED.value and results:
            raise ValueError("A queued objective run cannot contain test results")
    elif status == RunStatus.NOT_GRADEABLE.value:
        if category != "TEST_CONFIGURATION" or expected or results:
            raise ValueError("NOT_GRADEABLE requires TEST_CONFIGURATION and no planned test results")
    elif status == RunStatus.CANCELLED.value:
        if category != "CANCELLED":
            raise ValueError("A cancelled objective run requires the CANCELLED category")
        if any(result.outcome == TestOutcome.PENDING.value for result in results):
            raise ValueError("A terminal objective run cannot contain pending tests")
    elif status == RunStatus.INCOMPLETE.value:
        if category is None:
            raise ValueError("An incomplete objective run requires a failure category")
        if any(result.outcome == TestOutcome.PENDING.value for result in results):
            raise ValueError("A terminal objective run cannot contain pending tests")
        if category == "CANCELLED":
            raise ValueError("CANCELLED category requires a CANCELLED run status")
        if category == "TEST_CONFIGURATION":
            raise ValueError("TEST_CONFIGURATION requires a NOT_GRADEABLE run status")


def _validate_llm(evidence: SourceRunEvidence, status: str, category: str | None) -> tuple[CriterionInsufficiency, ...]:
    if evidence.objective_tests:
        raise ValueError("LLM evidence cannot contain objective test results")
    expected = _identifiers(evidence.expected_item_ids, field="expected LLM criterion IDs")
    criteria = evidence.llm_criteria
    if not isinstance(criteria, (tuple, list)):
        raise ValueError("llm_criteria must be a tuple or list")
    seen = set()
    insufficient = []
    for criterion in criteria:
        if not isinstance(criterion, LLMCriterionEvidence):
            raise ValueError("LLM criterion records must be LLMCriterionEvidence")
        if not _is_identifier(criterion.criterion_id):
            raise ValueError("LLM criterion IDs must be non-empty strings or UUIDs")
        if criterion.criterion_id in seen:
            raise ValueError("Duplicate LLM criterion evidence")
        seen.add(criterion.criterion_id)
        if criterion.criterion_id not in expected:
            raise ValueError("LLM criterion evidence contains an unexpected criterion ID")
        if type(criterion.evidence_sufficient) is not bool or type(criterion.required) is not bool:
            raise ValueError("LLM evidence_sufficient and required must be booleans")
        if not criterion.evidence_sufficient:
            insufficient.append(CriterionInsufficiency(
                source=EvidenceSource.LLM,
                criterion_id=criterion.criterion_id,
                required=criterion.required,
            ))

    if status == "COMPLETED":
        if category is not None:
            raise ValueError("A completed LLM run cannot have a failure category")
        if seen != set(expected):
            raise ValueError("A completed LLM run must contain every expected criterion result")
    elif status in {"QUEUED", "RUNNING", "FAILED"}:
        if status == "FAILED":
            if category is None:
                raise ValueError("A failed LLM run requires a failure category")
        elif category is not None:
            raise ValueError("An active LLM run cannot have a failure category")
        if criteria:
            raise ValueError("LLM criterion results are published only for completed runs")

    return tuple(sorted(insufficient, key=lambda item: str(item.criterion_id)))


def _failure_decision(
    source: EvidenceSource,
    status: str,
    category: str | None,
) -> SourceDecision:
    if source == EvidenceSource.OBJECTIVE:
        operational = category in _OBJECTIVE_OPERATIONAL_CATEGORIES
    else:
        operational = category in _LLM_OPERATIONAL_CATEGORIES

    if operational:
        code = f"{source.value}_{category}_FAILURE"
        return SourceDecision(
            source=source,
            outcome=DecisionOutcome.OPERATIONAL_FAILURE,
            reason_codes=("OPERATIONAL_FAILURE", code),
            failure_category=category,
        )
    if category == "INVALID_RESPONSE":
        reason = "RESPONSE_VALIDATION_FAILURE"
    elif status == RunStatus.NOT_GRADEABLE.value:
        reason = "SOURCE_NOT_GRADEABLE"
    elif status == RunStatus.CANCELLED.value or category in {"CANCELLED", "WORKER_INTERRUPTED", "EXPERIMENT_CANCELLED"}:
        reason = "RUN_CANCELLED_OR_INTERRUPTED"
    elif status in {"QUEUED", "RUNNING"}:
        reason = "RUN_NOT_COMPLETE"
    elif category is not None:
        reason = "UNMAPPED_FAILURE_CATEGORY"
    else:
        reason = "RUN_INCOMPLETE"
    return SourceDecision(
        source=source,
        outcome=DecisionOutcome.INSUFFICIENT_EVIDENCE,
        reason_codes=(reason,),
        failure_category=category,
    )


def assess_evidence(
    *,
    required_sources: Sequence[EvidenceSource | str],
    evidence_by_source: Mapping[EvidenceSource | str, SourceRunEvidence],
) -> EvidenceDecision:
    """Assess explicit evidence requirements without scoring or grade decisions.

    Required sources are non-empty and must be declared as OBJECTIVE and/or LLM.
    Evidence for undeclared but supported sources is ignored. A missing required
    record is insufficient evidence. Only completed, internally consistent runs
    can provide sufficient evidence. LLM criterion insufficiency is reported
    separately; it blocks the overall result only when that criterion is marked
    ``required=True`` by the caller.

    Operational failures are limited to Objective INFRASTRUCTURE, CAPACITY, and
    PERSISTENCE; and LLM PROVIDER_AUTHENTICATION, PROVIDER_TIMEOUT,
    PROVIDER_RATE_LIMIT, PROVIDER_UNAVAILABLE, and PERSISTENCE. Other recognized
    categories fail closed as insufficient evidence. Numeric scores are neither
    accepted nor compared.
    """
    if not isinstance(required_sources, Sequence) or isinstance(required_sources, (str, bytes)):
        raise ValueError("required_sources must be a non-empty sequence")
    if not isinstance(evidence_by_source, Mapping):
        raise ValueError("evidence_by_source must be a mapping")
    if not required_sources:
        raise ValueError("required_sources must not be empty")

    required = tuple(_source(value, field="required_sources") for value in required_sources)
    if len(set(required)) != len(required):
        raise ValueError("required_sources must not contain duplicates")

    normalized_evidence = {}
    for raw_source, record in evidence_by_source.items():
        source = _source(raw_source, field="evidence_by_source keys")
        if source in normalized_evidence:
            raise ValueError(f"Duplicate evidence source: {source.value}")
        normalized_evidence[source] = record

    source_decisions = []
    criterion_insufficiencies = []
    for source in sorted(required, key=lambda item: item.value):
        evidence = normalized_evidence.get(source)
        if evidence is None:
            source_decisions.append(SourceDecision(
                source=source,
                outcome=DecisionOutcome.INSUFFICIENT_EVIDENCE,
                reason_codes=("REQUIRED_SOURCE_MISSING",),
            ))
            continue
        if not isinstance(evidence, SourceRunEvidence):
            raise ValueError(f"{source.value} evidence must be SourceRunEvidence")
        record_source = _source(evidence.source, field="evidence.source")
        if record_source != source:
            raise ValueError("Evidence mapping key must match its source record")

        valid_statuses = _OBJECTIVE_STATUSES if source == EvidenceSource.OBJECTIVE else _LLM_STATUSES
        if not isinstance(evidence.run_status, str) or evidence.run_status not in valid_statuses:
            raise ValueError(f"Unsupported {source.value} run status")
        category = _category(evidence, source)

        if source == EvidenceSource.OBJECTIVE:
            _validate_objective(evidence, evidence.run_status, category)
            criterion_issues = ()
        else:
            criterion_issues = _validate_llm(evidence, evidence.run_status, category)
        criterion_insufficiencies.extend(criterion_issues)

        if evidence.run_status == (RunStatus.COMPLETED.value if source == EvidenceSource.OBJECTIVE else "COMPLETED"):
            required_criterion_issues = [
                issue for issue in criterion_issues if issue.required
            ]
            if required_criterion_issues:
                source_decisions.append(SourceDecision(
                    source=source,
                    outcome=DecisionOutcome.INSUFFICIENT_EVIDENCE,
                    reason_codes=("REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT",),
                ))
            else:
                source_decisions.append(SourceDecision(
                    source=source,
                    outcome=DecisionOutcome.SUFFICIENT_EVIDENCE,
                ))
        else:
            source_decisions.append(_failure_decision(source, evidence.run_status, category))

    if any(item.outcome == DecisionOutcome.OPERATIONAL_FAILURE for item in source_decisions):
        outcome = DecisionOutcome.OPERATIONAL_FAILURE
    elif any(item.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE for item in source_decisions):
        outcome = DecisionOutcome.INSUFFICIENT_EVIDENCE
    else:
        outcome = DecisionOutcome.SUFFICIENT_EVIDENCE

    reason_codes = tuple(dict.fromkeys(
        code for item in source_decisions for code in item.reason_codes
    ))
    return EvidenceDecision(
        contract_version=DECISION_CONTRACT_VERSION,
        outcome=outcome,
        reason_codes=reason_codes,
        source_decisions=tuple(source_decisions),
        criterion_insufficiencies=tuple(sorted(
            criterion_insufficiencies,
            key=lambda item: (item.source.value, str(item.criterion_id)),
        )),
    )
