"""Pure Phase 12A final-grade candidate calculation."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from enum import Enum
from uuid import UUID

from app.enums import EvaluationType
from app.grading.enums import RunStatus
from app.reliability.evidence import (
    DECISION_CONTRACT_VERSION,
    DecisionOutcome,
    EvidenceDecision,
    EvidenceSource,
)


AGGREGATION_POLICY_VERSION = "phase12a-weighted-source-v1"
OBJECTIVE_SCORE_QUANTUM = Decimal("0.001")
LLM_SCORE_QUANTUM = Decimal("0.0001")
MARKS_QUANTUM = Decimal("0.01")
WEIGHT_QUANTUM = Decimal("0.01")
FINAL_SCORE_QUANTUM = Decimal("0.01")
_ONE_HUNDRED = Decimal("100")


class AggregationReasonCode(str, Enum):
    INVALID_INPUT = "INVALID_INPUT"
    INVALID_NUMERIC = "INVALID_NUMERIC"
    INVALID_PRECISION = "INVALID_PRECISION"
    INVALID_RUBRIC = "INVALID_RUBRIC"
    DUPLICATE_CRITERION = "DUPLICATE_CRITERION"
    UNKNOWN_CRITERION = "UNKNOWN_CRITERION"
    MISSING_CRITERION_MAPPING = "MISSING_CRITERION_MAPPING"
    DUPLICATE_CRITERION_MAPPING = "DUPLICATE_CRITERION_MAPPING"
    INCOMPATIBLE_CRITERION_MAPPING = "INCOMPATIBLE_CRITERION_MAPPING"
    OVERLAPPING_CRITERIA = "OVERLAPPING_CRITERIA"
    HYBRID_UNSUPPORTED = "HYBRID_UNSUPPORTED"
    INVALID_WEIGHT = "INVALID_WEIGHT"
    WEIGHTS_MUST_TOTAL_100 = "WEIGHTS_MUST_TOTAL_100"
    MISSING_COMPONENT = "MISSING_COMPONENT"
    UNEXPECTED_COMPONENT = "UNEXPECTED_COMPONENT"
    COMPONENT_NOT_COMPLETED = "COMPONENT_NOT_COMPLETED"
    INVALID_OBJECTIVE_COUNTS = "INVALID_OBJECTIVE_COUNTS"
    INVALID_SCORE = "INVALID_SCORE"
    SCORE_SUMMARY_MISMATCH = "SCORE_SUMMARY_MISMATCH"
    MISSING_LLM_CRITERION = "MISSING_LLM_CRITERION"
    DUPLICATE_LLM_CRITERION = "DUPLICATE_LLM_CRITERION"
    UNKNOWN_LLM_CRITERION = "UNKNOWN_LLM_CRITERION"
    EVIDENCE_CONTRACT_INVALID = "EVIDENCE_CONTRACT_INVALID"
    EVIDENCE_COVERAGE_MISMATCH = "EVIDENCE_COVERAGE_MISMATCH"
    EVIDENCE_INSUFFICIENT = "EVIDENCE_INSUFFICIENT"
    OPERATIONAL_FAILURE = "OPERATIONAL_FAILURE"
    HUMAN_REVIEW_NOT_NUMERIC = "HUMAN_REVIEW_NOT_NUMERIC"


class GradeAggregationError(ValueError):
    """Safe validation failure with a stable machine-readable reason code."""

    def __init__(self, reason_code: AggregationReasonCode, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code.value


@dataclass(frozen=True)
class RubricCriterion:
    criterion_id: str | UUID
    evaluation_type: EvaluationType | str
    weight: Decimal
    max_marks: Decimal
    semantic_scope_ids: tuple[str, ...]


@dataclass(frozen=True)
class SourceRubricMapping:
    source: EvidenceSource | str
    criterion_ids: tuple[str | UUID, ...]


@dataclass(frozen=True)
class ObjectiveGradeComponent:
    run_id: str | UUID
    status: RunStatus | str
    total_tests: int
    passed_tests: int
    failed_tests: int
    correctness_percentage: Decimal


@dataclass(frozen=True)
class LLMCriterionScore:
    criterion_id: str | UUID
    awarded_marks: Decimal
    max_marks: Decimal
    evidence_sufficient: bool


@dataclass(frozen=True)
class LLMGradeComponent:
    run_id: str | UUID
    status: str
    validated_criterion_count: int
    raw_score: Decimal
    maximum_score: Decimal
    percentage: Decimal
    criteria: tuple[LLMCriterionScore, ...]


@dataclass(frozen=True)
class GradeComponentBreakdown:
    source: EvidenceSource
    run_id: str
    rubric_criterion_ids: tuple[str, ...]
    rubric_weight: Decimal
    score_percentage: Decimal
    weighted_contribution: Decimal


@dataclass(frozen=True)
class GradeCandidate:
    policy_version: str
    percentage: Decimal
    unrounded_percentage: Decimal
    components: tuple[GradeComponentBreakdown, ...]
    reason_codes: tuple[str, ...]


def _reject(reason_code: AggregationReasonCode, message: str) -> None:
    raise GradeAggregationError(reason_code, message)


def _enum_value(value: object) -> object:
    return value.value if isinstance(value, Enum) else value


def _sequence(value: object, label: str) -> tuple:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        _reject(AggregationReasonCode.INVALID_INPUT, f"{label} must be an ordered sequence")
    return tuple(value)


def _identifier(value: object, label: str) -> str:
    if isinstance(value, UUID):
        return str(value)
    if not isinstance(value, str) or not value or value != value.strip():
        _reject(AggregationReasonCode.INVALID_INPUT, f"{label} must be a nonempty identifier")
    try:
        return str(UUID(value))
    except ValueError:
        return value


def _decimal(
    value: object,
    label: str,
    *,
    quantum: Decimal,
    minimum: Decimal | None = None,
    maximum: Decimal | None = None,
) -> Decimal:
    if not isinstance(value, Decimal):
        _reject(AggregationReasonCode.INVALID_NUMERIC, f"{label} must be a Decimal")
    if not value.is_finite():
        _reject(AggregationReasonCode.INVALID_NUMERIC, f"{label} must be finite")
    if minimum is not None and value < minimum:
        _reject(AggregationReasonCode.INVALID_SCORE, f"{label} is below its allowed range")
    if maximum is not None and value > maximum:
        _reject(AggregationReasonCode.INVALID_SCORE, f"{label} is above its allowed range")
    try:
        rounded = value.quantize(quantum)
    except InvalidOperation:
        _reject(AggregationReasonCode.INVALID_PRECISION, f"{label} has unsupported precision")
    if rounded != value:
        _reject(AggregationReasonCode.INVALID_PRECISION, f"{label} exceeds its allowed precision")
    return value


def _run_id(value: object, label: str) -> str:
    try:
        return _identifier(value, label)
    except GradeAggregationError:
        raise


def _normalize_rubric(
    rubric_criteria: Sequence[RubricCriterion],
) -> tuple[tuple[RubricCriterion, ...], dict[str, str], dict[str, Decimal], dict[str, tuple[str, ...]]]:
    criteria = _sequence(rubric_criteria, "rubric_criteria")
    if not criteria:
        _reject(AggregationReasonCode.INVALID_RUBRIC, "At least one rubric criterion is required")

    normalized_types: dict[str, str] = {}
    weights: dict[str, Decimal] = {}
    scopes_by_id: dict[str, tuple[str, ...]] = {}
    seen_scopes: dict[str, str] = {}
    normalized_criteria = []

    for criterion in criteria:
        if not isinstance(criterion, RubricCriterion):
            _reject(AggregationReasonCode.INVALID_RUBRIC, "Every rubric entry must be a RubricCriterion")
        criterion_id = _identifier(criterion.criterion_id, "criterion_id")
        if criterion_id in normalized_types:
            _reject(AggregationReasonCode.DUPLICATE_CRITERION, "Rubric criterion identifiers must be unique")

        evaluation_type = _enum_value(criterion.evaluation_type)
        if evaluation_type == EvaluationType.HYBRID.value:
            _reject(AggregationReasonCode.HYBRID_UNSUPPORTED, "HYBRID rubric criteria are not supported")
        if evaluation_type not in {EvaluationType.TEST.value, EvaluationType.LLM.value}:
            _reject(AggregationReasonCode.INVALID_RUBRIC, "Rubric evaluation type is unsupported")

        weight = _decimal(
            criterion.weight,
            "rubric weight",
            quantum=WEIGHT_QUANTUM,
            minimum=WEIGHT_QUANTUM,
            maximum=_ONE_HUNDRED,
        )
        maximum = _decimal(
            criterion.max_marks,
            "rubric maximum marks",
            quantum=MARKS_QUANTUM,
            minimum=MARKS_QUANTUM,
            maximum=Decimal("999.99"),
        )

        raw_scopes = _sequence(criterion.semantic_scope_ids, "semantic_scope_ids")
        if not raw_scopes:
            _reject(AggregationReasonCode.INVALID_RUBRIC, "Every criterion needs explicit semantic scope identifiers")
        scopes = []
        for raw_scope in raw_scopes:
            if not isinstance(raw_scope, str) or not raw_scope or raw_scope != raw_scope.strip():
                _reject(AggregationReasonCode.INVALID_RUBRIC, "Semantic scope identifiers must be nonempty canonical strings")
            scope = raw_scope.casefold()
            if scope in scopes:
                _reject(AggregationReasonCode.OVERLAPPING_CRITERIA, "A criterion repeats a semantic scope identifier")
            if scope in seen_scopes:
                _reject(AggregationReasonCode.OVERLAPPING_CRITERIA, "Rubric criteria have overlapping semantic scope identifiers")
            scopes.append(scope)
            seen_scopes[scope] = criterion_id

        normalized_types[criterion_id] = evaluation_type
        weights[criterion_id] = weight
        scopes_by_id[criterion_id] = tuple(scopes)
        normalized_criteria.append(criterion)

    if sum(weights.values(), Decimal("0")) != _ONE_HUNDRED:
        _reject(AggregationReasonCode.WEIGHTS_MUST_TOTAL_100, "Rubric weights must total exactly 100.00")
    return tuple(normalized_criteria), normalized_types, weights, scopes_by_id


def _normalize_mappings(
    mappings: Sequence[SourceRubricMapping],
    criterion_types: dict[str, str],
) -> dict[EvidenceSource, tuple[str, ...]]:
    source_mappings: dict[EvidenceSource, tuple[str, ...]] = {}
    mapped_ids: set[str] = set()

    for mapping in _sequence(mappings, "source_mappings"):
        if not isinstance(mapping, SourceRubricMapping):
            _reject(AggregationReasonCode.INVALID_INPUT, "Every mapping must be a SourceRubricMapping")
        raw_source = _enum_value(mapping.source)
        try:
            source = EvidenceSource(raw_source)
        except (TypeError, ValueError):
            _reject(AggregationReasonCode.INVALID_INPUT, "Mapping source must be OBJECTIVE or LLM")
        if source in source_mappings:
            _reject(AggregationReasonCode.DUPLICATE_CRITERION_MAPPING, "Each source may be mapped only once")

        raw_ids = _sequence(mapping.criterion_ids, "mapped criterion_ids")
        if not raw_ids:
            _reject(AggregationReasonCode.MISSING_CRITERION_MAPPING, "Each declared source must map at least one criterion")
        ids = tuple(_identifier(value, "mapped criterion_id") for value in raw_ids)
        if len(set(ids)) != len(ids) or any(value in mapped_ids for value in ids):
            _reject(AggregationReasonCode.DUPLICATE_CRITERION_MAPPING, "Each rubric criterion must be mapped exactly once")
        for criterion_id in ids:
            if criterion_id not in criterion_types:
                _reject(AggregationReasonCode.UNKNOWN_CRITERION, "Source mapping references an unknown rubric criterion")
            expected_source = (
                EvidenceSource.OBJECTIVE
                if criterion_types[criterion_id] == EvaluationType.TEST.value
                else EvidenceSource.LLM
            )
            if source != expected_source:
                _reject(AggregationReasonCode.INCOMPATIBLE_CRITERION_MAPPING, "Source mapping conflicts with the rubric evaluation type")
        mapped_ids.update(ids)
        source_mappings[source] = ids

    expected_ids = set(criterion_types)
    if mapped_ids != expected_ids:
        _reject(AggregationReasonCode.MISSING_CRITERION_MAPPING, "Every rubric criterion must have exactly one source mapping")
    expected_sources = {
        EvidenceSource.OBJECTIVE if value == EvaluationType.TEST.value else EvidenceSource.LLM
        for value in criterion_types.values()
    }
    if set(source_mappings) != expected_sources:
        _reject(AggregationReasonCode.MISSING_CRITERION_MAPPING, "Every configured grading source must have an explicit mapping")
    return source_mappings


def _validate_evidence(
    decision: EvidenceDecision,
    required_sources: set[EvidenceSource],
    llm_criterion_ids: set[str],
) -> None:
    if not isinstance(decision, EvidenceDecision) or decision.contract_version != DECISION_CONTRACT_VERSION:
        _reject(AggregationReasonCode.EVIDENCE_CONTRACT_INVALID, "A supported Phase 10 evidence decision is required")

    source_decisions: dict[EvidenceSource, DecisionOutcome] = {}
    for item in decision.source_decisions:
        try:
            source = EvidenceSource(_enum_value(item.source))
            outcome = DecisionOutcome(_enum_value(item.outcome))
        except (AttributeError, TypeError, ValueError):
            _reject(AggregationReasonCode.EVIDENCE_CONTRACT_INVALID, "Evidence decision contains an unsupported source or outcome")
        if source in source_decisions:
            _reject(AggregationReasonCode.EVIDENCE_CONTRACT_INVALID, "Evidence decision contains a duplicate source")
        source_decisions[source] = outcome
    if set(source_decisions) != required_sources:
        _reject(AggregationReasonCode.EVIDENCE_COVERAGE_MISMATCH, "Phase 10 evidence must cover every required grading source")

    if DecisionOutcome.OPERATIONAL_FAILURE in source_decisions.values():
        _reject(AggregationReasonCode.OPERATIONAL_FAILURE, "Operational grading failures cannot produce a grade candidate")
    if (
        _enum_value(decision.outcome) != DecisionOutcome.SUFFICIENT_EVIDENCE.value
        or any(value != DecisionOutcome.SUFFICIENT_EVIDENCE for value in source_decisions.values())
    ):
        _reject(AggregationReasonCode.EVIDENCE_INSUFFICIENT, "Every required source must have sufficient Phase 10 evidence")

    for issue in decision.criterion_insufficiencies:
        if not issue.required:
            continue
        try:
            source = EvidenceSource(_enum_value(issue.source))
            criterion_id = _identifier(issue.criterion_id, "evidence criterion_id")
        except (AttributeError, TypeError, ValueError):
            _reject(AggregationReasonCode.EVIDENCE_CONTRACT_INVALID, "Evidence decision contains malformed criterion details")
        if source not in required_sources or source != EvidenceSource.LLM or criterion_id not in llm_criterion_ids:
            _reject(AggregationReasonCode.EVIDENCE_COVERAGE_MISMATCH, "Evidence criterion does not match the rubric mapping")
        _reject(AggregationReasonCode.EVIDENCE_INSUFFICIENT, "A required LLM criterion has insufficient evidence")


def _validate_objective(component: ObjectiveGradeComponent) -> Decimal:
    if not isinstance(component, ObjectiveGradeComponent):
        _reject(AggregationReasonCode.INVALID_INPUT, "Objective source requires an ObjectiveGradeComponent")
    run_id = _run_id(component.run_id, "objective run_id")
    del run_id
    if _enum_value(component.status) != RunStatus.COMPLETED.value:
        _reject(AggregationReasonCode.COMPONENT_NOT_COMPLETED, "Objective grading run is not complete")
    counts = (component.total_tests, component.passed_tests, component.failed_tests)
    if any(type(value) is not int for value in counts):
        _reject(AggregationReasonCode.INVALID_OBJECTIVE_COUNTS, "Objective test counts must be integers")
    total, passed, failed = counts
    if total <= 0 or passed < 0 or failed < 0 or passed + failed != total:
        _reject(AggregationReasonCode.INVALID_OBJECTIVE_COUNTS, "Objective test counts are incomplete or inconsistent")

    percentage = _decimal(
        component.correctness_percentage,
        "objective correctness percentage",
        quantum=OBJECTIVE_SCORE_QUANTUM,
        minimum=Decimal("0"),
        maximum=_ONE_HUNDRED,
    )
    with localcontext() as context:
        context.prec = 28
        expected = (Decimal(passed) / Decimal(total) * _ONE_HUNDRED).quantize(
            OBJECTIVE_SCORE_QUANTUM,
            rounding=ROUND_HALF_UP,
        )
    if percentage != expected:
        _reject(AggregationReasonCode.SCORE_SUMMARY_MISMATCH, "Objective percentage conflicts with its completed test counts")
    return percentage


def _validate_llm(
    component: LLMGradeComponent,
    expected_criterion_ids: tuple[str, ...],
    rubric_maxima: dict[str, Decimal],
) -> Decimal:
    if not isinstance(component, LLMGradeComponent):
        _reject(AggregationReasonCode.INVALID_INPUT, "LLM source requires an LLMGradeComponent")
    _run_id(component.run_id, "LLM run_id")
    if _enum_value(component.status) != "COMPLETED":
        _reject(AggregationReasonCode.COMPONENT_NOT_COMPLETED, "LLM grading run is not complete")
    if type(component.validated_criterion_count) is not int or component.validated_criterion_count <= 0:
        _reject(AggregationReasonCode.INVALID_SCORE, "LLM validated criterion count must be positive")

    scores = _sequence(component.criteria, "LLM criterion scores")
    if component.validated_criterion_count != len(scores):
        _reject(AggregationReasonCode.SCORE_SUMMARY_MISMATCH, "LLM validated criterion count conflicts with its results")
    score_by_id: dict[str, LLMCriterionScore] = {}
    for score in scores:
        if not isinstance(score, LLMCriterionScore):
            _reject(AggregationReasonCode.INVALID_INPUT, "Every LLM result must be an LLMCriterionScore")
        criterion_id = _identifier(score.criterion_id, "LLM criterion_id")
        if criterion_id in score_by_id:
            _reject(AggregationReasonCode.DUPLICATE_LLM_CRITERION, "LLM criterion results must be unique")
        if criterion_id not in rubric_maxima:
            _reject(AggregationReasonCode.UNKNOWN_LLM_CRITERION, "LLM result references an unmapped criterion")
        maximum = _decimal(
            score.max_marks,
            "LLM criterion maximum",
            quantum=MARKS_QUANTUM,
            minimum=MARKS_QUANTUM,
            maximum=Decimal("999.99"),
        )
        awarded = _decimal(
            score.awarded_marks,
            "LLM awarded marks",
            quantum=MARKS_QUANTUM,
            minimum=Decimal("0"),
            maximum=maximum,
        )
        if maximum != rubric_maxima[criterion_id]:
            _reject(AggregationReasonCode.SCORE_SUMMARY_MISMATCH, "LLM criterion maximum conflicts with the rubric")
        if type(score.evidence_sufficient) is not bool:
            _reject(AggregationReasonCode.INVALID_INPUT, "LLM evidence sufficiency must be boolean")
        if not score.evidence_sufficient:
            _reject(AggregationReasonCode.EVIDENCE_INSUFFICIENT, "Every mapped LLM criterion needs sufficient evidence")
        score_by_id[criterion_id] = score

    if set(score_by_id) != set(expected_criterion_ids):
        _reject(AggregationReasonCode.MISSING_LLM_CRITERION, "LLM results must cover every mapped LLM rubric criterion")

    raw_score = _decimal(
        component.raw_score,
        "LLM raw score",
        quantum=MARKS_QUANTUM,
        minimum=Decimal("0"),
    )
    maximum_score = _decimal(
        component.maximum_score,
        "LLM maximum score",
        quantum=MARKS_QUANTUM,
        minimum=MARKS_QUANTUM,
    )
    percentage = _decimal(
        component.percentage,
        "LLM percentage",
        quantum=LLM_SCORE_QUANTUM,
        minimum=Decimal("0"),
        maximum=_ONE_HUNDRED,
    )

    # Sum in rubric order so the result is deterministic regardless of result-row order.
    expected_raw = sum(
        (_decimal(score_by_id[criterion_id].awarded_marks, "LLM awarded marks", quantum=MARKS_QUANTUM,
                  minimum=Decimal("0"), maximum=rubric_maxima[criterion_id])
         for criterion_id in expected_criterion_ids),
        Decimal("0"),
    )
    expected_maximum = sum((rubric_maxima[item] for item in expected_criterion_ids), Decimal("0"))
    if raw_score != expected_raw or maximum_score != expected_maximum:
        _reject(AggregationReasonCode.SCORE_SUMMARY_MISMATCH, "LLM run totals conflict with its validated criterion results")
    with localcontext() as context:
        context.prec = 28
        expected_percentage = (raw_score / maximum_score * _ONE_HUNDRED).quantize(
            LLM_SCORE_QUANTUM,
            rounding=ROUND_HALF_UP,
        )
    if percentage != expected_percentage:
        _reject(AggregationReasonCode.SCORE_SUMMARY_MISMATCH, "LLM percentage conflicts with its validated run totals")
    return percentage


def calculate_grade_candidate(
    *,
    rubric_criteria: Sequence[RubricCriterion],
    source_mappings: Sequence[SourceRubricMapping],
    evidence_decision: EvidenceDecision,
    objective: ObjectiveGradeComponent | None = None,
    llm: LLMGradeComponent | None = None,
    human_review_outcome: object | None = None,
) -> GradeCandidate:
    """Calculate an in-memory candidate; never writes or authorizes grade release."""
    if human_review_outcome is not None:
        _reject(
            AggregationReasonCode.HUMAN_REVIEW_NOT_NUMERIC,
            "Human-review outcomes cannot provide numeric marks or authorize grade calculation",
        )

    criteria, criterion_types, weights, _scopes = _normalize_rubric(rubric_criteria)
    mappings = _normalize_mappings(source_mappings, criterion_types)
    required_sources = set(mappings)
    objective_ids = mappings.get(EvidenceSource.OBJECTIVE, ())
    llm_ids = mappings.get(EvidenceSource.LLM, ())

    if (EvidenceSource.OBJECTIVE in required_sources) != (objective is not None):
        code = AggregationReasonCode.MISSING_COMPONENT if objective is None else AggregationReasonCode.UNEXPECTED_COMPONENT
        _reject(code, "Objective component presence must match the rubric mapping")
    if (EvidenceSource.LLM in required_sources) != (llm is not None):
        code = AggregationReasonCode.MISSING_COMPONENT if llm is None else AggregationReasonCode.UNEXPECTED_COMPONENT
        _reject(code, "LLM component presence must match the rubric mapping")

    _validate_evidence(evidence_decision, required_sources, set(llm_ids))

    rubric_maxima = {
        _identifier(criterion.criterion_id, "criterion_id"): criterion.max_marks
        for criterion in criteria
        if criterion_types[_identifier(criterion.criterion_id, "criterion_id")] == EvaluationType.LLM.value
    }
    objective_percentage = _validate_objective(objective) if objective is not None else None
    llm_percentage = _validate_llm(llm, llm_ids, rubric_maxima) if llm is not None else None

    source_weights = {
        EvidenceSource.OBJECTIVE: sum((weights[item] for item in objective_ids), Decimal("0")),
        EvidenceSource.LLM: sum((weights[item] for item in llm_ids), Decimal("0")),
    }
    components = []
    reason_codes = ["PHASE10_SUFFICIENT_EVIDENCE"]
    unrounded = Decimal("0")
    for source, component, percentage, criterion_ids in (
        (EvidenceSource.OBJECTIVE, objective, objective_percentage, objective_ids),
        (EvidenceSource.LLM, llm, llm_percentage, llm_ids),
    ):
        if component is None or percentage is None:
            continue
        weight = source_weights[source]
        contribution = weight / _ONE_HUNDRED * percentage
        components.append(GradeComponentBreakdown(
            source=source,
            run_id=_run_id(component.run_id, f"{source.value} run_id"),
            rubric_criterion_ids=criterion_ids,
            rubric_weight=weight,
            score_percentage=percentage,
            weighted_contribution=contribution,
        ))
        unrounded += contribution
        reason_codes.append(f"{source.value}_COMPONENT_INCLUDED")

    try:
        candidate = unrounded.quantize(FINAL_SCORE_QUANTUM, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        _reject(AggregationReasonCode.INVALID_NUMERIC, "Final candidate percentage cannot be represented")
    if candidate < 0 or candidate > _ONE_HUNDRED:
        _reject(AggregationReasonCode.INVALID_SCORE, "Final candidate percentage is outside 0.00 to 100.00")
    reason_codes.append("FINAL_PERCENTAGE_ROUNDED_2DP_HALF_UP")
    return GradeCandidate(
        policy_version=AGGREGATION_POLICY_VERSION,
        percentage=candidate,
        unrounded_percentage=unrounded,
        components=tuple(components),
        reason_codes=tuple(reason_codes),
    )
