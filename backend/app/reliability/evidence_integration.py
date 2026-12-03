"""Read-only adapter from persisted grading records to Phase 10A evidence."""

import hashlib
import hmac
import json
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.enums import EvaluationType, TestStatus
from app.grading.enums import RunStatus, TestOutcome
from app.models.assignment import Assignment
from app.models.llm_grading import LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun
from app.models.rubric import Rubric
from app.models.submission import Submission
from app.models.test_case import TestCase
from app.reliability.evidence import (
    EvidenceDecision,
    EvidenceSource,
    LLMCriterionEvidence,
    ObjectiveTestEvidence,
    SourceRunEvidence,
    assess_evidence,
)


@dataclass(frozen=True)
class PersistedEvidenceAssessment:
    """The Phase 10A decision and exact selected run identities."""

    decision: EvidenceDecision
    selected_run_ids: tuple[tuple[EvidenceSource, UUID | None], ...]
    selection_reason_codes: tuple[str, ...] = ()


_STUDENT_FAILURES = {
    TestOutcome.WRONG_ANSWER,
    TestOutcome.COMPILE_ERROR,
    TestOutcome.RUNTIME_ERROR,
    TestOutcome.TIMEOUT,
    TestOutcome.MEMORY_LIMIT,
    TestOutcome.OUTPUT_LIMIT,
}
_OBJECTIVE_SNAPSHOT_KEYS = {
    "description", "constraints", "language", "input_format", "output_format",
}


def _value(value: object) -> object:
    return value.value if isinstance(value, Enum) else value


def _normalize_sources(values: Sequence[EvidenceSource | str]) -> tuple[EvidenceSource, ...]:
    if not isinstance(values, (tuple, list)) or not values:
        raise ValueError("required_sources must be a non-empty sequence")
    try:
        normalized = tuple(
            value if isinstance(value, EvidenceSource) else EvidenceSource(value)
            for value in values
        )
    except (TypeError, ValueError):
        raise ValueError("required_sources may contain only OBJECTIVE and LLM") from None
    if len(set(normalized)) != len(normalized):
        raise ValueError("required_sources must not contain duplicates")
    return normalized


def _normalize_criteria(values: Sequence[UUID | str]) -> tuple[UUID, ...]:
    if not isinstance(values, (tuple, list)):
        raise ValueError("required_criteria must be a tuple or list")
    normalized = []
    try:
        for value in values:
            normalized.append(value if isinstance(value, UUID) else UUID(value))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("required_criteria must contain valid criterion UUIDs") from None
    if len(set(normalized)) != len(normalized):
        raise ValueError("required_criteria must not contain duplicates")
    return tuple(normalized)


def _source_hash(submission: Submission) -> str:
    if not isinstance(submission.source_code, str):
        raise ValueError("Submission source is malformed")
    try:
        return hashlib.sha256(submission.source_code.encode("utf-8")).hexdigest()
    except UnicodeError:
        raise ValueError("Submission source is malformed") from None


def _current_assignment_snapshot(assignment: Assignment, submission: Submission) -> dict:
    return {
        "description": assignment.description,
        "constraints": assignment.constraints,
        "language": _value(submission.language),
        "input_format": assignment.input_format,
        "output_format": assignment.output_format,
    }


def _current_llm_rubric_snapshot(db: Session, assignment_id: UUID) -> list[dict]:
    criteria = list(db.scalars(
        select(Rubric)
        .where(Rubric.assignment_id == assignment_id)
        .order_by(Rubric.created_at.asc(), Rubric.id.asc())
        .execution_options(autoflush=False, populate_existing=True)
    ))
    snapshot = []
    for criterion in criteria:
        evaluation_type = _value(criterion.evaluation_type)
        if evaluation_type == EvaluationType.HYBRID.value:
            raise ValueError("Current rubric contains unsupported HYBRID criteria")
        if evaluation_type != EvaluationType.LLM.value:
            continue
        try:
            maximum = Decimal(str(criterion.max_marks))
            weight = Decimal(str(criterion.weight))
            if not maximum.is_finite() or not weight.is_finite():
                raise ValueError
            snapshot.append({
                "criterion_id": str(criterion.id),
                "name": criterion.criterion,
                "description": criterion.description,
                "max_marks": format(maximum, ".2f"),
                "weight": format(weight, ".2f"),
                "evaluation_type": EvaluationType.LLM.value,
            })
        except (ArithmeticError, TypeError, ValueError):
            raise ValueError("Current LLM rubric is malformed") from None
    return snapshot


def _snapshot_criterion_ids(snapshot: object) -> tuple[UUID, ...]:
    if not isinstance(snapshot, list) or not snapshot:
        raise ValueError("LLM rubric snapshot is missing or malformed")
    ids = []
    for criterion in snapshot:
        if not isinstance(criterion, dict):
            raise ValueError("LLM rubric snapshot is malformed")
        try:
            criterion_id = UUID(criterion["criterion_id"])
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError("LLM rubric snapshot is malformed") from None
        if criterion.get("evaluation_type") != EvaluationType.LLM.value:
            raise ValueError("LLM rubric snapshot contains an unsupported criterion")
        ids.append(criterion_id)
    if len(set(ids)) != len(ids):
        raise ValueError("LLM rubric snapshot contains duplicate criteria")
    return tuple(ids)


def _verify_llm_record(
    run: LLMGradingRun,
    submission: Submission,
    assignment: Assignment,
    current_source_hash: str,
    current_rubric_snapshot: list[dict],
    required_criteria: tuple[UUID, ...],
) -> SourceRunEvidence:
    if run.assignment_id != assignment.id or run.submission_id != submission.id:
        raise ValueError("Selected LLM run does not belong to this submission and assignment")
    if run.source_sha256 != current_source_hash:
        raise ValueError("Selected LLM run is stale for the current submission")
    if run.language != _value(submission.language) or run.language != _value(assignment.language):
        raise ValueError("Selected LLM run language is incompatible")

    expected_assignment = _current_assignment_snapshot(assignment, submission)
    if not isinstance(run.assignment_snapshot, dict) or set(run.assignment_snapshot) != _OBJECTIVE_SNAPSHOT_KEYS:
        raise ValueError("LLM assignment snapshot is malformed")
    if run.assignment_snapshot != expected_assignment:
        raise ValueError("Selected LLM run has a stale assignment snapshot")

    snapshot_ids = _snapshot_criterion_ids(run.rubric_snapshot)
    try:
        canonical = json.dumps(
            run.rubric_snapshot,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        raise ValueError("LLM rubric snapshot is malformed") from None
    digest = hashlib.sha256(canonical).hexdigest()
    if not isinstance(run.rubric_sha256, str) or not hmac.compare_digest(digest, run.rubric_sha256):
        raise ValueError("LLM rubric snapshot integrity check failed")
    if run.rubric_snapshot != current_rubric_snapshot:
        raise ValueError("Selected LLM run has a stale rubric snapshot")
    if not set(required_criteria).issubset(snapshot_ids):
        raise ValueError("required_criteria contains an ID outside the selected LLM rubric")

    results = tuple(run.results)
    if type(run.validated_criterion_count) is not int or run.validated_criterion_count != len(results):
        raise ValueError("LLM criterion result count is inconsistent")
    criterion_evidence = tuple(
        LLMCriterionEvidence(
            criterion_id=result.criterion_id_snapshot,
            evidence_sufficient=result.evidence_sufficient,
            required=result.criterion_id_snapshot in required_criteria,
        )
        for result in results
    )
    return SourceRunEvidence(
        source=EvidenceSource.LLM,
        run_status=run.status,
        failure_category=run.error_category,
        expected_item_ids=snapshot_ids,
        llm_criteria=criterion_evidence,
    )


def _verify_objective_record(
    db: Session,
    run: ObjectiveGradingRun,
    submission: Submission,
    assignment: Assignment,
    current_source_hash: str,
) -> SourceRunEvidence:
    if run.assignment_id != assignment.id or run.submission_id != submission.id:
        raise ValueError("Selected objective run does not belong to this submission and assignment")
    if run.source_sha256 != current_source_hash:
        raise ValueError("Selected objective run is stale for the current submission")
    if run.language != _value(submission.language) or run.language != _value(assignment.language):
        raise ValueError("Selected objective run language is incompatible")

    results = tuple(run.results)
    if type(run.total_tests) is not int or run.total_tests != len(results):
        raise ValueError("Objective test result count is inconsistent")
    passed = sum(_value(result.outcome) == TestOutcome.PASSED.value for result in results)
    failed = sum(_value(result.outcome) in {item.value for item in _STUDENT_FAILURES} for result in results)
    if run.passed_tests != passed or run.failed_tests != failed:
        raise ValueError("Objective run summary counts are inconsistent")

    current_tests = list(db.scalars(
        select(TestCase)
        .where(
            TestCase.assignment_id == assignment.id,
            TestCase.status == TestStatus.APPROVED,
        )
        .order_by(TestCase.created_at.asc(), TestCase.id.asc())
        .execution_options(autoflush=False, populate_existing=True)
    ))
    by_id = {}
    for test in current_tests:
        if test.id in by_id:
            raise ValueError("Current objective tests contain duplicate IDs")
        by_id[test.id] = test
    result_by_id = {}
    for result in results:
        test_id = result.test_case_id_snapshot
        if test_id in result_by_id:
            raise ValueError("Objective run contains duplicate test snapshots")
        result_by_id[test_id] = result
    if set(by_id) != set(result_by_id):
        raise ValueError("Selected objective run has a stale test-suite snapshot")
    for test_id, test in by_id.items():
        result = result_by_id[test_id]
        if (
            result.input_data != test.input
            or result.expected_output != test.expected_output
            or _value(result.visibility) != _value(test.visibility)
        ):
            raise ValueError("Selected objective run has a stale test-case snapshot")

    run_status = _value(run.status)
    # Pending rows are omitted; non-completed run status still fails closed.
    completed_results = tuple(
        ObjectiveTestEvidence(result.test_case_id_snapshot, _value(result.outcome))
        for result in results
        if run_status != RunStatus.QUEUED.value
        and _value(result.outcome) != TestOutcome.PENDING.value
    )
    return SourceRunEvidence(
        source=EvidenceSource.OBJECTIVE,
        run_status=run_status,
        failure_category=run.error_category,
        expected_item_ids=tuple(result_by_id),
        objective_tests=completed_results,
    )


def assess_persisted_evidence(
    db: Session,
    *,
    submission_id: UUID,
    required_sources: Sequence[EvidenceSource | str],
    required_criteria: Sequence[UUID | str],
    objective_run_id: UUID | None = None,
    llm_run_id: UUID | None = None,
) -> PersistedEvidenceAssessment:
    """Read persisted grading records and pass only validated evidence to 10A.

    Each provided run ID is an explicit selection. The function never queries
    for or chooses a "latest" run. A required source with no selected run is
    passed to Phase 10A as missing evidence. Selected IDs that do not exist or
    are incompatible raise ``ValueError`` without exposing record contents.
    """
    sources = _normalize_sources(required_sources)
    criteria = _normalize_criteria(required_criteria)
    required = set(sources)

    if EvidenceSource.OBJECTIVE not in required and objective_run_id is not None:
        raise ValueError("objective_run_id was supplied for an undeclared source")
    if EvidenceSource.LLM not in required and llm_run_id is not None:
        raise ValueError("llm_run_id was supplied for an undeclared source")
    if EvidenceSource.LLM not in required and criteria:
        raise ValueError("required_criteria requires LLM to be a declared source")
    if objective_run_id is not None and not isinstance(objective_run_id, UUID):
        raise ValueError("objective_run_id must be a UUID")
    if llm_run_id is not None and not isinstance(llm_run_id, UUID):
        raise ValueError("llm_run_id must be a UUID")
    if not isinstance(submission_id, UUID):
        raise ValueError("submission_id must be a UUID")
    if len(db.new) or len(db.dirty) or len(db.deleted):
        raise ValueError("Evidence assessment requires a session with no pending changes")

    with db.no_autoflush:
        pair = db.execute(
            select(Submission, Assignment)
            .join(Assignment, Assignment.id == Submission.assignment_id)
            .where(Submission.id == submission_id)
            .execution_options(autoflush=False, populate_existing=True)
        ).first()
        if pair is None:
            raise ValueError("Submission or assignment was not found")
        submission, assignment = pair
        source_hash = _source_hash(submission)
        current_rubric = _current_llm_rubric_snapshot(db, assignment.id)

        if criteria and not set(criteria).issubset(_snapshot_criterion_ids(current_rubric)):
            raise ValueError("required_criteria contains an ID outside the current LLM rubric")

        evidence_by_source = {}
        selected_ids = {
            EvidenceSource.OBJECTIVE: objective_run_id,
            EvidenceSource.LLM: llm_run_id,
        }
        selection_reason_codes = []

        for source, run_id, model in (
            (EvidenceSource.OBJECTIVE, objective_run_id, ObjectiveGradingRun),
            (EvidenceSource.LLM, llm_run_id, LLMGradingRun),
        ):
            if source not in required or run_id is not None:
                continue
            attempt_ids = tuple(db.scalars(
                select(model.id)
                .where(model.submission_id == submission.id)
                .execution_options(autoflush=False)
            ))
            if len(attempt_ids) == 1:
                selection_reason_codes.append(f"{source.value}_RUN_ID_REQUIRED")
            elif len(attempt_ids) > 1:
                selection_reason_codes.append(f"{source.value}_RUN_SELECTION_AMBIGUOUS")

        if EvidenceSource.OBJECTIVE in required and objective_run_id is not None:
            objective_run = db.scalar(
                select(ObjectiveGradingRun)
                .where(ObjectiveGradingRun.id == objective_run_id)
                .options(selectinload(ObjectiveGradingRun.results))
                .execution_options(autoflush=False, populate_existing=True)
            )
            if objective_run is None:
                raise ValueError("Selected objective grading run was not found")
            evidence_by_source[EvidenceSource.OBJECTIVE] = _verify_objective_record(
                db, objective_run, submission, assignment, source_hash,
            )

        if EvidenceSource.LLM in required and llm_run_id is not None:
            llm_run = db.scalar(
                select(LLMGradingRun)
                .where(LLMGradingRun.id == llm_run_id)
                .options(selectinload(LLMGradingRun.results))
                .execution_options(autoflush=False, populate_existing=True)
            )
            if llm_run is None:
                raise ValueError("Selected LLM grading run was not found")
            evidence_by_source[EvidenceSource.LLM] = _verify_llm_record(
                llm_run, submission, assignment, source_hash,
                current_rubric, criteria,
            )

        decision = assess_evidence(
            required_sources=sources,
            evidence_by_source=evidence_by_source,
        )

    return PersistedEvidenceAssessment(
        decision=decision,
        selected_run_ids=tuple(
            (source, selected_ids[source])
            for source in sorted(sources, key=lambda item: item.value)
        ),
        selection_reason_codes=tuple(selection_reason_codes),
    )
