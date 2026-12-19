"""Read-only evidence integration tests use only the isolated SQLite fixture."""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy import event

from app.enums import EvaluationType, ProgrammingLanguage
from app.execution.models import ExecutionErrorCategory, ExecutionResult, ExecutionStatus
from app.grading.enums import RunStatus
from app.models import (
    LLMCriterionResult,
    LLMGradingRun,
    ObjectiveGradingRun,
    Rubric,
    Submission,
    User,
)
from app.reliability.evidence import DECISION_CONTRACT_VERSION, DecisionOutcome, EvidenceSource
from app.reliability.evidence_integration import assess_persisted_evidence
from app.services.llm_grading_service import enqueue_llm_grading
from app.services.objective_grading_service import enqueue_objective_grading


class FakeExecutor:
    def __init__(self, *results):
        self.results = list(results)

    def execute(self, _request, *, cancel_event=None):
        value = self.results.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value


@pytest.fixture
def llm_settings():
    from app.llm_grading.config import LLMGradingSettings

    return LLMGradingSettings(
        provider="openai_compatible",
        model="synthetic-integration-test",
        api_key="synthetic-only-test-key",
        retry_base_seconds=0,
    )


def create_objective_run(db_session, records, users, *, outcomes=None):
    case = records.add_test("synthetic input", "synthetic output")
    queued = enqueue_objective_grading(
        db_session, records.assignment.id, records.submission.id,
        actor=users["instructor"],
    )
    if outcomes is None:
        outcomes = [
            ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                stdout=case.expected_output,
                exit_code=0,
            ),
        ]
    from app.grading.worker import ObjectiveGradingWorker

    completed = ObjectiveGradingWorker(
        db_session, executor=FakeExecutor(*outcomes),
    ).process_run(queued.id)
    db_session.expire_all()
    return db_session.get(ObjectiveGradingRun, completed.id)


def create_llm_run(
    db_session,
    records,
    users,
    llm_settings,
    *,
    evidence_sufficient=True,
    status="COMPLETED",
    error_category=None,
):
    rubric = Rubric(
        assignment_id=records.assignment.id,
        criterion="Synthetic readability",
        description="Use clear structure.",
        max_marks=Decimal("5.00"),
        weight=Decimal("100.00"),
        evaluation_type=EvaluationType.LLM,
    )
    db_session.add(rubric)
    db_session.commit()
    run = enqueue_llm_grading(
        db_session, records.assignment.id, records.submission.id,
        actor=users["instructor"], settings=llm_settings,
    )
    run.status = status
    run.completed_at = datetime.now(timezone.utc)
    if status == "COMPLETED":
        run.validated_criterion_count = 1
        run.llm_raw_score = Decimal("3.00")
        run.llm_maximum_score = Decimal("5.00")
        run.llm_percentage = Decimal("60.0000")
        run.results = [LLMCriterionResult(
            criterion_id_snapshot=rubric.id,
            position=1,
            name=rubric.criterion,
            description=rubric.description,
            max_marks=Decimal("5.00"),
            awarded_marks=Decimal("3.00"),
            explanation="Synthetic test-only explanation.",
            evidence=[{
                "kind": "DIRECT",
                "line_start": 1,
                "line_end": 1,
                "excerpt": "int main()",
                "description": "Synthetic test-only evidence.",
            }],
            suggestions=[],
            evidence_sufficient=evidence_sufficient,
        )]
    else:
        run.error_category = error_category
    db_session.commit()
    db_session.expire_all()
    return db_session.get(LLMGradingRun, run.id), rubric


def assess(db_session, records, **kwargs):
    return assess_persisted_evidence(
        db_session,
        submission_id=records.submission.id,
        **kwargs,
    )


def test_valid_completed_objective_record_uses_phase_10a_contract(
    db_session, objective_records, users,
):
    run = create_objective_run(db_session, objective_records, users)

    result = assess(
        db_session,
        objective_records,
        required_sources=("OBJECTIVE",),
        required_criteria=(),
        objective_run_id=run.id,
    )

    assert result.decision.contract_version == DECISION_CONTRACT_VERSION
    assert result.decision.outcome == DecisionOutcome.SUFFICIENT_EVIDENCE
    assert result.selected_run_ids == ((EvidenceSource.OBJECTIVE, run.id),)


def test_valid_completed_llm_record_requires_explicit_criterion_declaration(
    db_session, objective_records, users, llm_settings,
):
    run, rubric = create_llm_run(db_session, objective_records, users, llm_settings)

    result = assess(
        db_session,
        objective_records,
        required_sources=("LLM",),
        required_criteria=(rubric.id,),
        llm_run_id=run.id,
    )

    assert result.decision.outcome == DecisionOutcome.SUFFICIENT_EVIDENCE
    assert result.decision.criterion_insufficiencies == ()


def test_combined_records_must_match_submission_and_snapshots(
    db_session, objective_records, users, llm_settings,
):
    objective = create_objective_run(db_session, objective_records, users)
    llm, rubric = create_llm_run(db_session, objective_records, users, llm_settings)

    result = assess(
        db_session,
        objective_records,
        required_sources=("OBJECTIVE", "LLM"),
        required_criteria=(rubric.id,),
        objective_run_id=objective.id,
        llm_run_id=llm.id,
    )

    assert result.decision.outcome == DecisionOutcome.SUFFICIENT_EVIDENCE
    assert {source for source, _ in result.selected_run_ids} == {
        EvidenceSource.OBJECTIVE, EvidenceSource.LLM,
    }


def test_missing_required_run_is_insufficient_without_choosing_an_attempt(
    db_session, objective_records,
):
    result = assess(
        db_session,
        objective_records,
        required_sources=("OBJECTIVE",),
        required_criteria=(),
    )

    assert result.decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert result.decision.reason_codes == ("REQUIRED_SOURCE_MISSING",)
    assert result.selected_run_ids == ((EvidenceSource.OBJECTIVE, None),)
    assert result.selection_reason_codes == ()


def test_multiple_attempts_are_never_silently_selected(
    db_session, objective_records, users,
):
    first = create_objective_run(db_session, objective_records, users)
    second = create_objective_run(db_session, objective_records, users)
    assert first.id != second.id

    result = assess(
        db_session,
        objective_records,
        required_sources=("OBJECTIVE",),
        required_criteria=(),
    )

    assert result.decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert result.selected_run_ids == ((EvidenceSource.OBJECTIVE, None),)
    assert result.selection_reason_codes == ("OBJECTIVE_RUN_SELECTION_AMBIGUOUS",)


def test_single_existing_attempt_still_requires_explicit_selection(
    db_session, objective_records, users,
):
    create_objective_run(db_session, objective_records, users)

    result = assess(
        db_session,
        objective_records,
        required_sources=("OBJECTIVE",),
        required_criteria=(),
    )

    assert result.decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert result.selection_reason_codes == ("OBJECTIVE_RUN_ID_REQUIRED",)


def test_incomplete_run_and_documented_operational_failure_remain_distinct(
    db_session, objective_records, users,
):
    incomplete = create_objective_run(
        db_session,
        objective_records,
        users,
        outcomes=[
            ExecutionResult(
                status=ExecutionStatus.SYSTEM_ERROR,
                error_category=ExecutionErrorCategory.INFRASTRUCTURE,
                error="Synthetic infrastructure failure.",
            ),
        ],
    )
    decision = assess(
        db_session,
        objective_records,
        required_sources=("OBJECTIVE",),
        required_criteria=(),
        objective_run_id=incomplete.id,
    ).decision

    assert incomplete.status == RunStatus.INCOMPLETE
    assert decision.outcome == DecisionOutcome.OPERATIONAL_FAILURE
    assert "OBJECTIVE_INFRASTRUCTURE_FAILURE" in decision.reason_codes


def test_incomplete_non_operational_objective_run_remains_insufficient(
    db_session, objective_records, users,
):
    run = create_objective_run(db_session, objective_records, users)
    run.status = RunStatus.INCOMPLETE
    run.correctness_percentage = None
    run.error_category = "CONFIGURATION"
    db_session.commit()

    decision = assess(
        db_session,
        objective_records,
        required_sources=("OBJECTIVE",),
        required_criteria=(),
        objective_run_id=run.id,
    ).decision

    assert decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert decision.reason_codes == ("UNMAPPED_FAILURE_CATEGORY",)


def test_unmapped_incomplete_llm_failure_is_not_reclassified_as_operational(
    db_session, objective_records, users, llm_settings,
):
    run, _rubric = create_llm_run(
        db_session,
        objective_records,
        users,
        llm_settings,
        status="FAILED",
        error_category="INTERNAL_ERROR",
    )

    decision = assess(
        db_session,
        objective_records,
        required_sources=("LLM",),
        required_criteria=(),
        llm_run_id=run.id,
    ).decision

    assert decision.outcome == DecisionOutcome.INSUFFICIENT_EVIDENCE
    assert decision.reason_codes == ("UNMAPPED_FAILURE_CATEGORY",)


@pytest.mark.parametrize(
    ("required", "expected"),
    [(True, DecisionOutcome.INSUFFICIENT_EVIDENCE),
     (False, DecisionOutcome.SUFFICIENT_EVIDENCE)],
)
def test_llm_insufficient_criterion_respects_explicit_requirement(
    db_session, objective_records, users, llm_settings, required, expected,
):
    run, rubric = create_llm_run(
        db_session,
        objective_records,
        users,
        llm_settings,
        evidence_sufficient=False,
    )
    required_criteria = (rubric.id,) if required else ()

    decision = assess(
        db_session,
        objective_records,
        required_sources=("LLM",),
        required_criteria=required_criteria,
        llm_run_id=run.id,
    ).decision

    assert decision.outcome == expected
    assert decision.criterion_insufficiencies[0].required is required


def test_selected_run_for_another_submission_is_rejected(
    db_session, objective_records, users,
):
    run = create_objective_run(db_session, objective_records, users)
    other_submission = Submission(
        assignment_id=objective_records.assignment.id,
        student_id=users["other_student"].id,
        submission_number=1,
        source_code=objective_records.submission.source_code,
        language=ProgrammingLanguage.CPP,
        status="SUBMITTED",
    )
    db_session.add(other_submission)
    db_session.commit()

    with pytest.raises(ValueError, match="does not belong"):
        assess_persisted_evidence(
            db_session,
            submission_id=other_submission.id,
            required_sources=("OBJECTIVE",),
            required_criteria=(),
            objective_run_id=run.id,
        )


@pytest.mark.parametrize("changed", ["assignment", "rubric"])
def test_stale_llm_assignment_or_rubric_snapshot_is_rejected(
    db_session, objective_records, users, llm_settings, changed,
):
    run, rubric = create_llm_run(db_session, objective_records, users, llm_settings)
    if changed == "assignment":
        objective_records.assignment.description = "Changed synthetic assignment."
    else:
        rubric.description = "Changed synthetic rubric."
    db_session.commit()

    with pytest.raises(ValueError, match="stale"):
        assess(
            db_session,
            objective_records,
            required_sources=("LLM",),
            required_criteria=(rubric.id,),
            llm_run_id=run.id,
        )


def test_stale_objective_test_snapshot_is_rejected(
    db_session, objective_records, users,
):
    run = create_objective_run(db_session, objective_records, users)
    objective_records.add_test("new synthetic input", "new synthetic output")

    with pytest.raises(ValueError, match="stale test-suite"):
        assess(
            db_session,
            objective_records,
            required_sources=("OBJECTIVE",),
            required_criteria=(),
            objective_run_id=run.id,
        )


def test_mismatched_objective_and_llm_sources_are_rejected(
    db_session, objective_records, users, llm_settings,
):
    objective = create_objective_run(db_session, objective_records, users)
    llm, rubric = create_llm_run(db_session, objective_records, users, llm_settings)
    llm.source_sha256 = hashlib.sha256(b"a different source").hexdigest()
    db_session.commit()

    with pytest.raises(ValueError, match="stale"):
        assess(
            db_session,
            objective_records,
            required_sources=("OBJECTIVE", "LLM"),
            required_criteria=(rubric.id,),
            objective_run_id=objective.id,
            llm_run_id=llm.id,
        )


def test_invalid_record_identity_and_malformed_snapshot_are_rejected(
    db_session, objective_records, users, llm_settings,
):
    run, rubric = create_llm_run(db_session, objective_records, users, llm_settings)
    run.rubric_sha256 = "0" * 64
    db_session.commit()

    with pytest.raises(ValueError, match="integrity check"):
        assess(
            db_session,
            objective_records,
            required_sources=("LLM",),
            required_criteria=(rubric.id,),
            llm_run_id=run.id,
        )
    with pytest.raises(ValueError, match="criterion UUIDs"):
        assess(
            db_session,
            objective_records,
            required_sources=("LLM",),
            required_criteria=("not-a-uuid",),
        )


def test_repeated_assessment_is_deterministic_read_only_and_assigns_no_grade(
    db_session, objective_records, users, llm_settings,
):
    objective = create_objective_run(db_session, objective_records, users)
    llm, rubric = create_llm_run(db_session, objective_records, users, llm_settings)
    statements = []

    def record_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
        operation = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else ""
        if operation in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            statements.append(operation)

    event.listen(db_session.get_bind(), "before_cursor_execute", record_statement)
    try:
        arguments = {
            "required_sources": ("OBJECTIVE", "LLM"),
            "required_criteria": (rubric.id,),
            "objective_run_id": objective.id,
            "llm_run_id": llm.id,
        }
        first = assess(db_session, objective_records, **arguments)
        second = assess(db_session, objective_records, **arguments)
    finally:
        event.remove(db_session.get_bind(), "before_cursor_execute", record_statement)

    assert first == second
    assert statements == []
    assert objective_records.submission.status == "SUBMITTED"
    assert not hasattr(first, "final_grade")
    assert "private-source" not in repr(first)


def test_session_with_pending_changes_is_rejected_without_flushing(
    db_session, objective_records,
):
    submission_id = objective_records.submission.id
    objective_records.submission.status = "GRADED"
    assert objective_records.submission in db_session.dirty

    with pytest.raises(ValueError, match="no pending changes"):
        assess_persisted_evidence(
            db_session,
            submission_id=submission_id,
            required_sources=("OBJECTIVE",),
            required_criteria=(),
        )

    assert objective_records.submission.status == "GRADED"
    assert objective_records.submission in db_session.dirty


def test_required_criteria_and_run_ids_must_belong_to_declared_sources(
    db_session, objective_records,
):
    with pytest.raises(ValueError, match="requires LLM"):
        assess(
            db_session,
            objective_records,
            required_sources=("OBJECTIVE",),
            required_criteria=(uuid4(),),
        )
    with pytest.raises(ValueError, match="undeclared source"):
        assess(
            db_session,
            objective_records,
            required_sources=("OBJECTIVE",),
            required_criteria=(),
            llm_run_id=uuid4(),
        )
