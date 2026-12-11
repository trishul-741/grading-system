"""Trusted persisted-input adapter for the Phase 12A grade candidate engine."""

import hashlib
import hmac
import json
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.auth.authorization import (
    authenticated_actor,
    require_assignment_manage,
    require_assignment_staff,
)
from app.enums import AssignmentStatus, EvaluationType
from app.grading.aggregation import (
    AGGREGATION_POLICY_VERSION,
    GradeCandidate,
    GradeAggregationError,
    LLMGradeComponent,
    LLMCriterionScore,
    ObjectiveGradeComponent,
    RubricCriterion,
    SourceRubricMapping,
    calculate_grade_candidate,
)
from app.grading.errors import GradingError
from app.models.assignment import Assignment
from app.models.escalation import EscalationCase
from app.models.escalation_review import (
    EscalationReviewEvent,
    EscalationReviewSubmission,
)
from app.models.grade_aggregation import GradeAggregationApproval
from app.models.llm_grading import LLMGradingRun, LLMCriterionResult
from app.models.objective_grading import ObjectiveGradingRun, ObjectiveTestResult
from app.models.rubric import Rubric
from app.models.submission import Submission
from app.models.test_case import TestCase
from app.models.user import User
from app.reliability.evidence import DecisionOutcome, EvidenceSource
from app.reliability.evidence_integration import assess_persisted_evidence
from app.reliability.human_review import (
    REVIEW_DECISION_CONTRACT_VERSION,
    HumanReviewOutcome,
    ReviewState,
    derive_review_state,
)
from app.schemas.grade_aggregation import GradeAggregationApprovalCreate
from app.services.grading_configuration import (
    advance_grading_configuration_version,
    lock_assignment_configuration,
)


class GradeAggregationWorkflowError(GradingError):
    """Sanitized workflow error with a stable machine-readable code."""

    def __init__(self, status_code: int, reason_code: str, detail: str) -> None:
        super().__init__(status_code, detail)
        self.reason_code = reason_code


@dataclass(frozen=True)
class PersistedGradeCandidate:
    assignment_id: UUID
    submission_id: UUID
    approval_id: UUID
    configuration_version: int
    selected_run_ids: tuple[tuple[EvidenceSource, UUID | None], ...]
    candidate: GradeCandidate
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class _PersistedGradeAssessment:
    candidate: PersistedGradeCandidate
    submission_status: str
    configuration_sha256: str
    component_breakdown: tuple[dict[str, object], ...]
    evidence_snapshot: dict[str, object]
    human_review_snapshot: dict[str, object]


def _fail(reason_code: str, detail: str, status_code: int = 409) -> None:
    raise GradeAggregationWorkflowError(status_code, reason_code, detail)


def _value(value: object) -> object:
    return value.value if isinstance(value, Enum) else value


def _digest(value: object) -> str:
    try:
        encoded = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        _fail("CONFIGURATION_INVALID", "Grading configuration is malformed")
    return hashlib.sha256(encoded).hexdigest()


def _money(value: object, label: str, *, maximum: Decimal) -> Decimal:
    try:
        number = Decimal(str(value))
        valid = (
            number.is_finite()
            and Decimal("0") < number <= maximum
            and number == number.quantize(Decimal("0.01"))
        )
    except (ArithmeticError, TypeError, ValueError):
        valid = False
        number = Decimal("0")
    if not valid:
        _fail("CONFIGURATION_INVALID", f"{label} is invalid")
    return number


def _text(value: object, label: str, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or "\x00" in value:
        _fail("CONFIGURATION_INVALID", f"{label} is invalid")
    try:
        value.encode("utf-8")
    except UnicodeError:
        _fail("CONFIGURATION_INVALID", f"{label} is invalid")
    return value


def _configuration_snapshot(
    assignment: Assignment,
    rubrics: Sequence[Rubric],
    approved_tests: Sequence[TestCase],
) -> dict:
    rubric_snapshot = []
    total_weight = Decimal("0")
    for rubric in rubrics:
        evaluation_type = _value(rubric.evaluation_type)
        if evaluation_type not in {EvaluationType.TEST.value, EvaluationType.LLM.value}:
            _fail("UNSUPPORTED_RUBRIC", "Rubric contains an unsupported evaluation type")
        weight = _money(rubric.weight, "Rubric weight", maximum=Decimal("100"))
        maximum = _money(rubric.max_marks, "Rubric maximum", maximum=Decimal("999.99"))
        total_weight += weight
        rubric_snapshot.append({
            "criterion_id": str(rubric.id),
            "criterion": _text(rubric.criterion, "Rubric criterion"),
            "description": _text(rubric.description, "Rubric description", optional=True),
            "max_marks": format(maximum, ".2f"),
            "weight": format(weight, ".2f"),
            "evaluation_type": evaluation_type,
        })
    if not rubric_snapshot or total_weight != Decimal("100.00"):
        _fail("RUBRIC_WEIGHT_TOTAL_INVALID", "Rubric weights must total exactly 100.00")
    if sum(item["evaluation_type"] == EvaluationType.TEST.value for item in rubric_snapshot) > 1:
        _fail("MULTIPLE_TEST_CRITERIA_UNSUPPORTED", "At most one TEST criterion is supported")
    if any(item["evaluation_type"] == EvaluationType.HYBRID.value for item in rubric_snapshot):
        _fail("HYBRID_UNSUPPORTED", "HYBRID criteria are not supported")

    test_snapshot = []
    for test in approved_tests:
        test_snapshot.append({
            "test_case_id": str(test.id),
            "input": _text(test.input, "Approved test input"),
            "expected_output": _text(test.expected_output, "Approved expected output"),
            "visibility": _value(test.visibility),
            "source": _value(test.source),
            "category": _value(test.category),
            "status": _value(test.status),
        })

    return {
        "assignment": {
            "description": _text(assignment.description, "Assignment description"),
            "constraints": _text(assignment.constraints, "Assignment constraints", optional=True),
            "language": _value(assignment.language),
            "input_format": _text(assignment.input_format, "Assignment input format", optional=True),
            "output_format": _text(assignment.output_format, "Assignment output format", optional=True),
        },
        "rubrics": rubric_snapshot,
        "approved_tests": test_snapshot,
    }


def _validate_mapping_request(
    request: GradeAggregationApprovalCreate,
    *,
    rubrics: Sequence[Rubric],
    approved_tests: Sequence[TestCase],
) -> list[dict]:
    if not isinstance(request, GradeAggregationApprovalCreate):
        _fail("MAPPING_INPUT_INVALID", "A validated mapping approval request is required", 422)
    if request.semantic_non_overlap_confirmed is not True:
        _fail("SEMANTIC_OVERLAP_NOT_CONFIRMED", "Explicit semantic non-overlap approval is required", 422)

    rubric_by_id = {rubric.id: rubric for rubric in rubrics}
    request_by_id = {}
    for item in request.mappings:
        if item.criterion_id in request_by_id:
            _fail("DUPLICATE_CRITERION_MAPPING", "Each rubric criterion must be mapped exactly once", 422)
        request_by_id[item.criterion_id] = item
    if set(request_by_id) != set(rubric_by_id):
        _fail("CRITERION_MAPPING_COVERAGE_INVALID", "Every current rubric criterion must be mapped exactly once", 422)

    approved_test_uuid_set = {test.id for test in approved_tests}
    approved_test_ids = tuple(str(test.id) for test in approved_tests)
    if any(_value(test.status) != "APPROVED" for test in approved_tests):
        _fail("CONFIGURATION_INVALID", "Approved test selection is inconsistent")

    scopes_seen: set[str] = set()
    snapshot = []
    for rubric in rubrics:
        item = request_by_id[rubric.id]
        evaluation_type = _value(rubric.evaluation_type)
        expected_source = (
            EvidenceSource.OBJECTIVE
            if evaluation_type == EvaluationType.TEST.value
            else EvidenceSource.LLM
            if evaluation_type == EvaluationType.LLM.value
            else None
        )
        if expected_source is None or item.source != expected_source:
            _fail("INCOMPATIBLE_CRITERION_MAPPING", "Mapping source conflicts with the persisted rubric type", 422)

        statement = item.semantic_scope_statement.strip()
        if not statement or "\x00" in statement:
            _fail("SEMANTIC_SCOPE_INVALID", "Every criterion needs an explicit semantic scope statement", 422)
        normalized_scopes = []
        for raw_scope in item.semantic_scope_ids:
            if not isinstance(raw_scope, str) or not raw_scope or raw_scope != raw_scope.strip():
                _fail("SEMANTIC_SCOPE_INVALID", "Semantic scope identifiers must be nonempty canonical text", 422)
            normalized = raw_scope.casefold()
            if normalized in scopes_seen:
                _fail("OVERLAPPING_SEMANTIC_SCOPE", "Semantic scope identifiers must not overlap", 422)
            scopes_seen.add(normalized)
            normalized_scopes.append(raw_scope)

        if expected_source == EvidenceSource.OBJECTIVE:
            if not approved_test_ids or set(item.objective_test_ids) != approved_test_uuid_set or (
                len(item.objective_test_ids) != len(approved_test_ids)
            ):
                _fail(
                    "OBJECTIVE_TEST_MAPPING_INCOMPLETE",
                    "The TEST criterion must map explicitly to the complete approved test suite",
                    422,
                )
            test_ids = list(approved_test_ids)
        else:
            if item.objective_test_ids:
                _fail("INCOMPATIBLE_CRITERION_MAPPING", "LLM criteria cannot map objective test IDs", 422)
            test_ids = []

        snapshot.append({
            "criterion_id": str(rubric.id),
            "source": expected_source.value,
            "objective_test_ids": test_ids,
            "semantic_scope_ids": normalized_scopes,
            "semantic_scope_statement": statement,
        })
    return snapshot


def approve_grade_aggregation_configuration(
    db: Session,
    assignment_id: UUID,
    request: GradeAggregationApprovalCreate,
    *,
    actor: User,
) -> GradeAggregationApproval:
    """Create an immutable, manager-approved mapping for one configuration version."""
    if not isinstance(assignment_id, UUID):
        _fail("ASSIGNMENT_ID_INVALID", "Assignment ID must be a UUID", 422)
    if db.new or db.dirty or db.deleted:
        _fail("SESSION_NOT_CLEAN", "Mapping approval requires a session with no pending changes")

    try:
        require_assignment_manage(db, assignment_id, actor)
        current_actor = authenticated_actor(db, actor)
        assignment = lock_assignment_configuration(db, assignment_id)
        rubrics = list(db.scalars(
            select(Rubric)
            .where(Rubric.assignment_id == assignment_id)
            .order_by(Rubric.created_at, Rubric.id)
            .with_for_update()
            .execution_options(autoflush=False, populate_existing=True)
        ))
        approved_tests = list(db.scalars(
            select(TestCase)
            .where(TestCase.assignment_id == assignment_id, TestCase.status == "APPROVED")
            .order_by(TestCase.created_at, TestCase.id)
            .with_for_update()
            .execution_options(autoflush=False, populate_existing=True)
        ))
        mapping_snapshot = _validate_mapping_request(
            request,
            rubrics=rubrics,
            approved_tests=approved_tests,
        )
        configuration = _configuration_snapshot(assignment, rubrics, approved_tests)
        fingerprint = _digest({
            "configuration": configuration,
            "mapping": mapping_snapshot,
            "policy_version": AGGREGATION_POLICY_VERSION,
        })
        current_approval = db.scalar(select(GradeAggregationApproval).where(
            GradeAggregationApproval.assignment_id == assignment.id,
            GradeAggregationApproval.configuration_version == assignment.grading_config_version,
        ))
        if (current_approval is not None
                and current_approval.configuration_sha256 == fingerprint
                and current_approval.semantic_non_overlap_confirmed is True
                and current_approval.policy_version == AGGREGATION_POLICY_VERSION):
            db.commit()
            db.refresh(current_approval)
            return current_approval
        version = advance_grading_configuration_version(assignment)
        approval = GradeAggregationApproval(
            id=uuid4(),
            assignment_id=assignment.id,
            configuration_version=version,
            configuration_sha256=fingerprint,
            mapping_snapshot=mapping_snapshot,
            semantic_non_overlap_confirmed=True,
            policy_version=AGGREGATION_POLICY_VERSION,
            approved_by_id=current_actor.id,
        )
        db.add(approval)
        db.commit()
        db.refresh(approval)
        return approval
    except GradeAggregationWorkflowError:
        db.rollback()
        raise
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        _fail("MAPPING_APPROVAL_CONFLICT", "Mapping approval conflicted with another configuration change")
    except SQLAlchemyError:
        db.rollback()
        _fail("MAPPING_APPROVAL_STORAGE_UNAVAILABLE", "Mapping approval storage is unavailable", 503)


def list_grade_aggregation_approvals(
    db: Session,
    assignment_id: UUID,
    *,
    actor: User,
) -> list[GradeAggregationApproval]:
    try:
        require_assignment_manage(db, assignment_id, actor)
        return list(db.scalars(
            select(GradeAggregationApproval)
            .where(GradeAggregationApproval.assignment_id == assignment_id)
            .order_by(GradeAggregationApproval.configuration_version)
            .execution_options(autoflush=False, populate_existing=True)
        ))
    except HTTPException:
        raise
    except SQLAlchemyError:
        db.rollback()
        _fail("MAPPING_APPROVAL_STORAGE_UNAVAILABLE", "Mapping approval storage is unavailable", 503)


def _parse_approval_mapping(
    approval: GradeAggregationApproval,
    rubrics: Sequence[Rubric],
    approved_tests: Sequence[TestCase],
) -> tuple[tuple[RubricCriterion, ...], tuple[SourceRubricMapping, ...], tuple[UUID, ...]]:
    entries = approval.mapping_snapshot
    if not isinstance(entries, list) or not entries:
        _fail("MAPPING_APPROVAL_INVALID", "Approved mapping is malformed")
    by_id = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {
            "criterion_id", "source", "objective_test_ids", "semantic_scope_ids",
            "semantic_scope_statement",
        }:
            _fail("MAPPING_APPROVAL_INVALID", "Approved mapping is malformed")
        try:
            criterion_id = UUID(entry["criterion_id"])
            source = EvidenceSource(entry["source"])
        except (AttributeError, TypeError, ValueError):
            _fail("MAPPING_APPROVAL_INVALID", "Approved mapping is malformed")
        if criterion_id in by_id:
            _fail("MAPPING_APPROVAL_INVALID", "Approved mapping contains duplicate criteria")
        by_id[criterion_id] = (source, entry)

    if set(by_id) != {rubric.id for rubric in rubrics}:
        _fail("MAPPING_APPROVAL_INVALID", "Approved mapping no longer covers the current rubric")

    approved_test_ids = tuple(str(test.id) for test in approved_tests)
    mapped_source_ids: dict[EvidenceSource, list[UUID]] = {}
    criteria = []
    llm_criterion_ids = []
    for rubric in rubrics:
        source, entry = by_id[rubric.id]
        evaluation_type = _value(rubric.evaluation_type)
        expected_source = (
            EvidenceSource.OBJECTIVE
            if evaluation_type == EvaluationType.TEST.value
            else EvidenceSource.LLM
            if evaluation_type == EvaluationType.LLM.value
            else None
        )
        if source != expected_source:
            _fail("MAPPING_APPROVAL_INVALID", "Approved mapping conflicts with the rubric")

        raw_scope_ids = entry["semantic_scope_ids"]
        if (
            not isinstance(raw_scope_ids, list)
            or not raw_scope_ids
            or any(not isinstance(scope, str) or not scope or scope != scope.strip() for scope in raw_scope_ids)
            or not isinstance(entry["semantic_scope_statement"], str)
            or not entry["semantic_scope_statement"].strip()
        ):
            _fail("MAPPING_APPROVAL_INVALID", "Approved semantic scope is malformed")
        try:
            objective_test_ids = tuple(str(UUID(value)) for value in entry["objective_test_ids"])
        except (TypeError, ValueError, AttributeError):
            _fail("MAPPING_APPROVAL_INVALID", "Approved objective test mapping is malformed")
        if source == EvidenceSource.OBJECTIVE:
            if not approved_test_ids or objective_test_ids != approved_test_ids:
                _fail("MAPPING_APPROVAL_STALE", "Approved objective mapping no longer matches the test suite")
        elif objective_test_ids:
            _fail("MAPPING_APPROVAL_INVALID", "LLM mapping unexpectedly contains objective tests")

        mapped_source_ids.setdefault(source, []).append(rubric.id)
        if source == EvidenceSource.LLM:
            llm_criterion_ids.append(rubric.id)
        criteria.append(RubricCriterion(
            criterion_id=rubric.id,
            evaluation_type=evaluation_type,
            weight=Decimal(str(rubric.weight)),
            max_marks=Decimal(str(rubric.max_marks)),
            semantic_scope_ids=tuple(raw_scope_ids),
        ))

    source_mappings = tuple(
        SourceRubricMapping(source=source, criterion_ids=tuple(ids))
        for source, ids in sorted(mapped_source_ids.items(), key=lambda item: item[0].value)
    )
    return tuple(criteria), source_mappings, tuple(llm_criterion_ids)


def _lock_selected_run(
    db: Session,
    *,
    model,
    run_id: UUID | None,
    assignment_id: UUID,
    submission_id: UUID,
    results_relationship,
):
    if run_id is None:
        return None
    return db.scalar(
        select(model)
        .where(
            model.id == run_id,
            model.assignment_id == assignment_id,
            model.submission_id == submission_id,
        )
        .options(selectinload(results_relationship))
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _review_sources_and_criteria(case: EscalationCase) -> tuple[set[EvidenceSource], set[UUID]]:
    try:
        if not isinstance(case.required_sources, list) or not case.required_sources:
            raise ValueError
        sources = {EvidenceSource(value) for value in case.required_sources}
        if len(sources) != len(case.required_sources) or EvidenceSource.LLM not in sources:
            raise ValueError
        if not isinstance(case.required_criteria, list) or not case.required_criteria:
            raise ValueError
        criteria = {UUID(value) for value in case.required_criteria}
        if len(criteria) != len(case.required_criteria):
            raise ValueError
        if (
            case.evidence_outcome != DecisionOutcome.INSUFFICIENT_EVIDENCE.value
            or case.recommendation != "HUMAN_REVIEW_CANDIDATE"
            or not isinstance(case.reason_codes, list)
            or "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT" not in case.reason_codes
            or "LLM_CRITERION_EVIDENCE_INSUFFICIENT" not in case.reason_codes
        ):
            raise ValueError
        if case.selected_llm_run_id is None:
            raise ValueError
        if EvidenceSource.OBJECTIVE not in sources and case.selected_objective_run_id is not None:
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        _fail("REVIEW_APPLICABILITY_UNPROVABLE", "Human-review applicability cannot be established reliably")
    return sources, criteria


def _check_applicable_reviews(
    db: Session,
    *,
    assignment_id: UUID,
    submission_id: UUID,
    selected_llm_run_id: UUID | None,
    llm_criterion_ids: set[UUID],
) -> tuple[tuple[str, ...], tuple[dict[str, object], ...]]:
    cases = list(db.scalars(
        select(EscalationCase)
        .where(
            EscalationCase.assignment_id == assignment_id,
            EscalationCase.submission_id == submission_id,
        )
        .order_by(EscalationCase.created_at, EscalationCase.id)
        .execution_options(autoflush=False, populate_existing=True)
    ))
    reason_codes = []
    blockers = []
    snapshots = []
    for case in cases:
        _, required_criteria = _review_sources_and_criteria(case)
        if case.selected_llm_run_id != selected_llm_run_id:
            continue
        if not required_criteria.intersection(llm_criterion_ids):
            _fail("REVIEW_APPLICABILITY_UNPROVABLE", "Human-review applicability cannot be established reliably")

        events = list(db.scalars(
            select(EscalationReviewEvent)
            .where(EscalationReviewEvent.case_id == case.id)
            .order_by(EscalationReviewEvent.sequence)
            .execution_options(autoflush=False, populate_existing=True)
        ))
        try:
            workflow = derive_review_state(events)
        except (AttributeError, TypeError, ValueError):
            _fail("REVIEW_HISTORY_INVALID", "Applicable human-review history is invalid")

        if workflow.state != ReviewState.RESOLVED:
            blockers.append("APPLICABLE_REVIEW_NOT_RESOLVED")
            continue
        if workflow.review_submission_id is None or workflow.reviewer_id is None:
            _fail("REVIEW_HISTORY_INVALID", "Applicable human-review history is invalid")
        review = db.scalar(
            select(EscalationReviewSubmission)
            .where(
                EscalationReviewSubmission.id == workflow.review_submission_id,
                EscalationReviewSubmission.case_id == case.id,
            )
            .execution_options(autoflush=False, populate_existing=True)
        )
        try:
            record_criteria = tuple(UUID(value) for value in review.criterion_ids)
            valid = (
                review is not None
                and review.reviewer_id == workflow.reviewer_id
                and review.selected_objective_run_id == case.selected_objective_run_id
                and review.selected_llm_run_id == case.selected_llm_run_id
                and record_criteria == tuple(UUID(value) for value in case.required_criteria)
                and review.decision_contract_version == REVIEW_DECISION_CONTRACT_VERSION
                and isinstance(review.rationale, str)
                and 1 <= len(review.rationale.strip()) <= 4000
            )
            outcome = HumanReviewOutcome(review.outcome) if valid else None
        except (AttributeError, TypeError, ValueError):
            valid = False
            outcome = None
        if not valid or outcome is None:
            _fail("REVIEW_RECORD_INVALID", "Applicable human-review record is invalid")
        if outcome in {
            HumanReviewOutcome.EVIDENCE_INSUFFICIENT,
            HumanReviewOutcome.INCONCLUSIVE,
        }:
            blockers.append("APPLICABLE_REVIEW_ADVERSE")
        else:
            reason_codes.append("RESOLVED_REVIEW_SUFFICIENT_NOT_GRADE_AUTHORITY")
        snapshots.append({
            "case_id": str(case.id),
            "required_sources": list(case.required_sources),
            "required_criteria": list(case.required_criteria),
            "selected_objective_run_id": (
                str(case.selected_objective_run_id)
                if case.selected_objective_run_id is not None
                else None
            ),
            "selected_llm_run_id": str(case.selected_llm_run_id),
            "workflow_state": workflow.state.value,
            "review_submission_id": str(review.id),
            "reviewer_id": str(review.reviewer_id),
            "outcome": outcome.value,
            "decision_contract_version": review.decision_contract_version,
        })

    if blockers:
        _fail(blockers[0], "Applicable human-review findings block this grade candidate")
    return tuple(reason_codes), tuple(snapshots)


def _assess_persisted_grade_candidate(
    db: Session,
    assignment_id: UUID,
    submission_id: UUID,
    *,
    objective_run_id: UUID | None,
    llm_run_id: UUID | None,
    actor: User,
    require_submitted: bool = False,
) -> _PersistedGradeAssessment:
    """Assess explicit persisted runs while retaining locks for the caller."""
    if (
        not isinstance(assignment_id, UUID)
        or not isinstance(submission_id, UUID)
        or (objective_run_id is not None and not isinstance(objective_run_id, UUID))
        or (llm_run_id is not None and not isinstance(llm_run_id, UUID))
    ):
        _fail("RUN_SELECTION_INVALID", "Assignment, submission, and selected run IDs must be UUIDs", 422)
    if db.new or db.dirty or db.deleted:
        _fail("SESSION_NOT_CLEAN", "Candidate assessment requires a session with no pending changes")

    try:
        require_assignment_staff(db, assignment_id, actor)
        assignment = lock_assignment_configuration(db, assignment_id)
        if assignment.status not in {AssignmentStatus.PUBLISHED, AssignmentStatus.CLOSED}:
            _fail("ASSIGNMENT_NOT_GRADEABLE", "Assignment is not available for grade assessment")
        version = assignment.grading_config_version
        if type(version) is not int or version < 1:
            _fail("MAPPING_NOT_APPROVED", "No current approved grading mapping exists")

        rubrics = list(db.scalars(
            select(Rubric)
            .where(Rubric.assignment_id == assignment_id)
            .order_by(Rubric.created_at, Rubric.id)
            .with_for_update()
            .execution_options(autoflush=False, populate_existing=True)
        ))
        approved_tests = list(db.scalars(
            select(TestCase)
            .where(TestCase.assignment_id == assignment_id, TestCase.status == "APPROVED")
            .order_by(TestCase.created_at, TestCase.id)
            .with_for_update()
            .execution_options(autoflush=False, populate_existing=True)
        ))
        approval = db.scalar(
            select(GradeAggregationApproval)
            .where(
                GradeAggregationApproval.assignment_id == assignment_id,
                GradeAggregationApproval.configuration_version == version,
            )
            .execution_options(autoflush=False, populate_existing=True)
        )
        if approval is None:
            _fail("MAPPING_APPROVAL_STALE", "Current grading configuration has no matching approval")
        if (
            approval.semantic_non_overlap_confirmed is not True
            or approval.policy_version != AGGREGATION_POLICY_VERSION
        ):
            _fail("MAPPING_APPROVAL_INVALID", "Current mapping approval is invalid")

        rubric_criteria, source_mappings, llm_criterion_ids = _parse_approval_mapping(
            approval,
            rubrics,
            approved_tests,
        )
        if not source_mappings:
            _fail("MAPPING_APPROVAL_INVALID", "Current mapping approval is empty")
        required_sources = {item.source for item in source_mappings}
        if (EvidenceSource.OBJECTIVE in required_sources) != (objective_run_id is not None):
            _fail("RUN_SELECTION_INVALID", "An explicit objective run is required exactly when mapped")
        if (EvidenceSource.LLM in required_sources) != (llm_run_id is not None):
            _fail("RUN_SELECTION_INVALID", "An explicit LLM run is required exactly when mapped")

        with db.no_autoflush:
            initial_submission = db.scalar(
                select(Submission)
                .where(
                    Submission.id == submission_id,
                    Submission.assignment_id == assignment_id,
                )
                .execution_options(populate_existing=True)
            )
        if initial_submission is None:
            _fail("SUBMISSION_NOT_FOUND", "Submission was not found", 404)

        objective_run = _lock_selected_run(
            db,
            model=ObjectiveGradingRun,
            run_id=objective_run_id,
            assignment_id=assignment_id,
            submission_id=submission_id,
            results_relationship=ObjectiveGradingRun.results,
        )
        if objective_run_id is not None and objective_run is None:
            _fail("OBJECTIVE_RUN_NOT_FOUND", "Selected objective run does not belong to this submission", 404)
        llm_run = _lock_selected_run(
            db,
            model=LLMGradingRun,
            run_id=llm_run_id,
            assignment_id=assignment_id,
            submission_id=submission_id,
            results_relationship=LLMGradingRun.results,
        )
        if llm_run_id is not None and llm_run is None:
            _fail("LLM_RUN_NOT_FOUND", "Selected LLM run does not belong to this submission", 404)

        submission = db.scalar(
            select(Submission)
            .where(Submission.id == submission_id, Submission.assignment_id == assignment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if submission is None:
            _fail("SUBMISSION_NOT_FOUND", "Submission was not found", 404)
        if submission.language != assignment.language:
            _fail("LANGUAGE_MISMATCH", "Submission language is incompatible with its assignment")
        if require_submitted and submission.status != "SUBMITTED":
            _fail("SUBMISSION_STATUS_INELIGIBLE", "Submission is not in an eligible status")

        if objective_run is not None:
            if objective_run.configuration_version != version:
                _fail("OBJECTIVE_RUN_STALE", "Selected objective run predates the approved configuration")
            list(db.scalars(
                select(ObjectiveTestResult)
                .where(ObjectiveTestResult.grading_run_id == objective_run.id)
                .order_by(ObjectiveTestResult.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ))
        llm_results = []
        if llm_run is not None:
            if llm_run.configuration_version != version:
                _fail("LLM_RUN_STALE", "Selected LLM run predates the approved configuration")
            llm_results = list(db.scalars(
                select(LLMCriterionResult)
                .where(LLMCriterionResult.run_id == llm_run.id)
                .order_by(LLMCriterionResult.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ))

        configuration = _configuration_snapshot(assignment, rubrics, approved_tests)
        fingerprint = _digest({
            "configuration": configuration,
            "mapping": approval.mapping_snapshot,
            "policy_version": AGGREGATION_POLICY_VERSION,
        })
        if not hmac.compare_digest(fingerprint, approval.configuration_sha256):
            _fail("MAPPING_APPROVAL_STALE", "Current grading configuration differs from its approval")

        assessment = assess_persisted_evidence(
            db,
            submission_id=submission_id,
            required_sources=tuple(sorted(required_sources, key=lambda source: source.value)),
            required_criteria=llm_criterion_ids,
            objective_run_id=objective_run_id,
            llm_run_id=llm_run_id,
        )
        if assessment.decision.outcome != DecisionOutcome.SUFFICIENT_EVIDENCE:
            reason_code = (
                "PHASE10_OPERATIONAL_FAILURE"
                if assessment.decision.outcome == DecisionOutcome.OPERATIONAL_FAILURE
                else "PHASE10_EVIDENCE_INSUFFICIENT"
            )
            _fail(reason_code, "Phase 10 evidence is not sufficient for grade assessment")

        review_reasons, review_snapshots = _check_applicable_reviews(
            db,
            assignment_id=assignment_id,
            submission_id=submission_id,
            selected_llm_run_id=llm_run_id,
            llm_criterion_ids=set(llm_criterion_ids),
        )

        objective_component = None
        if objective_run is not None:
            if objective_run.correctness_percentage is None:
                _fail("OBJECTIVE_RESULT_INCOMPLETE", "Selected objective run has no numeric score")
            objective_component = ObjectiveGradeComponent(
                run_id=objective_run.id,
                status=objective_run.status,
                total_tests=objective_run.total_tests,
                passed_tests=objective_run.passed_tests,
                failed_tests=objective_run.failed_tests,
                correctness_percentage=Decimal(str(objective_run.correctness_percentage)),
            )
        llm_component = None
        if llm_run is not None:
            if (
                llm_run.llm_raw_score is None
                or llm_run.llm_maximum_score is None
                or llm_run.llm_percentage is None
            ):
                _fail("LLM_RESULT_INCOMPLETE", "Selected LLM run has no complete numeric score")
            llm_component = LLMGradeComponent(
                run_id=llm_run.id,
                status=llm_run.status,
                validated_criterion_count=llm_run.validated_criterion_count,
                raw_score=Decimal(str(llm_run.llm_raw_score)),
                maximum_score=Decimal(str(llm_run.llm_maximum_score)),
                percentage=Decimal(str(llm_run.llm_percentage)),
                criteria=tuple(
                    LLMCriterionScore(
                        criterion_id=result.criterion_id_snapshot,
                        awarded_marks=Decimal(str(result.awarded_marks)),
                        max_marks=Decimal(str(result.max_marks)),
                        evidence_sufficient=result.evidence_sufficient,
                    )
                    for result in llm_results
                ),
            )

        try:
            candidate = calculate_grade_candidate(
                rubric_criteria=rubric_criteria,
                source_mappings=source_mappings,
                evidence_decision=assessment.decision,
                objective=objective_component,
                llm=llm_component,
            )
        except GradeAggregationError as error:
            _fail(error.reason_code, "Selected grading inputs are not eligible for aggregation")

        selections = tuple(
            (source, objective_run_id if source == EvidenceSource.OBJECTIVE else llm_run_id)
            for source in sorted(required_sources, key=lambda item: item.value)
        )
        persisted_candidate = PersistedGradeCandidate(
            assignment_id=assignment_id,
            submission_id=submission_id,
            approval_id=approval.id,
            configuration_version=version,
            selected_run_ids=selections,
            candidate=candidate,
            reason_codes=(
                "MAPPING_APPROVED",
                "CONFIGURATION_FRESH",
                "PHASE10_SUFFICIENT_EVIDENCE",
                *review_reasons,
                *candidate.reason_codes,
            ),
        )
        component_details = []
        for component in candidate.components:
            detail: dict[str, object] = {
                "source": component.source.value,
                "run_id": component.run_id,
                "rubric_criterion_ids": list(component.rubric_criterion_ids),
                "rubric_weight": str(component.rubric_weight),
                "score_percentage": str(component.score_percentage),
                "weighted_contribution": str(component.weighted_contribution),
            }
            if component.source == EvidenceSource.OBJECTIVE and objective_run is not None:
                detail["objective_counts"] = {
                    "total_tests": objective_run.total_tests,
                    "passed_tests": objective_run.passed_tests,
                    "failed_tests": objective_run.failed_tests,
                }
            elif component.source == EvidenceSource.LLM and llm_run is not None:
                detail["llm_scores"] = {
                    "raw_score": str(llm_run.llm_raw_score),
                    "maximum_score": str(llm_run.llm_maximum_score),
                    "criteria": [
                        {
                            "criterion_id": str(result.criterion_id_snapshot),
                            "awarded_marks": str(result.awarded_marks),
                            "maximum_marks": str(result.max_marks),
                            "evidence_sufficient": result.evidence_sufficient,
                        }
                        for result in llm_results
                    ],
                }
            component_details.append(detail)
        evidence_snapshot = {
            "outcome": assessment.decision.outcome.value,
            "contract_version": assessment.decision.contract_version,
            "reason_codes": list(assessment.decision.reason_codes),
            "source_decisions": [
                {
                    "source": item.source.value,
                    "outcome": item.outcome.value,
                    "reason_codes": list(item.reason_codes),
                    "failure_category": item.failure_category,
                }
                for item in assessment.decision.source_decisions
            ],
            "criterion_insufficiencies": [
                {
                    "source": item.source.value,
                    "criterion_id": str(item.criterion_id),
                    "required": item.required,
                    "reason_code": item.reason_code,
                }
                for item in assessment.decision.criterion_insufficiencies
            ],
        }
        return _PersistedGradeAssessment(
            candidate=persisted_candidate,
            submission_status=str(_value(submission.status)),
            configuration_sha256=fingerprint,
            component_breakdown=tuple(component_details),
            evidence_snapshot=evidence_snapshot,
            human_review_snapshot={
                "contract_version": REVIEW_DECISION_CONTRACT_VERSION,
                "applicable_reviews": list(review_snapshots),
            },
        )
    except GradeAggregationWorkflowError:
        db.rollback()
        raise
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        _fail("CANDIDATE_STORAGE_UNAVAILABLE", "Grade candidate assessment storage is unavailable", 503)
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
        db.rollback()
        _fail("CANDIDATE_INPUT_INVALID", "Persisted grading inputs are malformed or stale")


def calculate_persisted_grade_candidate(
    db: Session,
    assignment_id: UUID,
    submission_id: UUID,
    *,
    objective_run_id: UUID | None,
    llm_run_id: UUID | None,
    actor: User,
) -> PersistedGradeCandidate:
    """Assess explicit persisted runs and return an in-memory candidate only."""
    assessment = _assess_persisted_grade_candidate(
        db,
        assignment_id,
        submission_id,
        objective_run_id=objective_run_id,
        llm_run_id=llm_run_id,
        actor=actor,
    )
    db.rollback()
    return assessment.candidate
