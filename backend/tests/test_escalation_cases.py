"""Phase 11B persistence tests use only the isolated SQLite fixture."""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.enums import EvaluationType
from app.grading.errors import GradingError
from app.models import (
    AssignmentTAMembership,
    EscalationAuditEvent,
    EscalationCase,
    LLMCriterionResult,
    LLMGradingRun,
    Rubric,
    Submission,
)
from app.reliability.evidence import EvidenceSource
from app.services.escalation_service import (
    create_escalation_case,
    get_escalation_audit_history,
    get_escalation_case,
    list_escalation_cases,
)


@pytest.fixture
def case_llm_settings():
    from app.llm_grading.config import LLMGradingSettings

    return LLMGradingSettings(
        provider="openai_compatible",
        model="synthetic-phase11b",
        api_key="synthetic-test-only-key",
        retry_base_seconds=0,
    )


def create_llm_evidence(
    db_session,
    objective_records,
    users,
    case_llm_settings,
    *,
    evidence_sufficient=False,
    status="COMPLETED",
    error_category=None,
    rubric=None,
):
    from app.services.llm_grading_service import enqueue_llm_grading

    if rubric is None:
        rubric = Rubric(
            assignment_id=objective_records.assignment.id,
            criterion="Synthetic explanation",
            description="Use a clear method.",
            max_marks=Decimal("5.00"),
            weight=Decimal("100.00"),
            evaluation_type=EvaluationType.LLM,
        )
        db_session.add(rubric)
        db_session.commit()
    run = enqueue_llm_grading(
        db_session,
        objective_records.assignment.id,
        objective_records.submission.id,
        actor=users["instructor"],
        settings=case_llm_settings,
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
                "excerpt": "synthetic excerpt",
                "description": "synthetic fixture only",
            }],
            suggestions=[],
            evidence_sufficient=evidence_sufficient,
        )]
    else:
        run.error_category = error_category
    db_session.commit()
    db_session.expire_all()
    return db_session.get(LLMGradingRun, run.id), rubric


def create_candidate(
    db_session,
    objective_records,
    users,
    run,
    rubric,
    *,
    actor=None,
):
    return create_escalation_case(
        db_session,
        objective_records.assignment.id,
        objective_records.submission.id,
        required_sources=(EvidenceSource.LLM,),
        required_criteria=(rubric.id,),
        llm_run_id=run.id,
        actor=actor or users["instructor"],
    )


def test_eligible_case_persists_fresh_decision_and_audit_atomically(
    db_session, objective_records, users, case_llm_settings, monkeypatch,
):
    from app.reliability import evidence_integration, escalation
    from app.services import escalation_service

    run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    before_status = objective_records.submission.status
    before_source = objective_records.submission.source_code
    assessment_calls = []
    recommendation_calls = []
    original_assess = evidence_integration.assess_persisted_evidence
    original_recommend = escalation.recommend_escalation

    def assess_spy(*args, **kwargs):
        assessment_calls.append(kwargs.copy())
        return original_assess(*args, **kwargs)

    def recommend_spy(assessment, *, assessment_is_current):
        recommendation_calls.append(assessment_is_current)
        return original_recommend(
            assessment,
            assessment_is_current=assessment_is_current,
        )

    monkeypatch.setattr(escalation_service, "assess_persisted_evidence", assess_spy)
    monkeypatch.setattr(escalation_service, "recommend_escalation", recommend_spy)

    case = create_candidate(
        db_session, objective_records, users, run, rubric,
    )

    assert case.assignment_id == objective_records.assignment.id
    assert case.submission_id == objective_records.submission.id
    assert case.selected_objective_run_id is None
    assert case.selected_llm_run_id == run.id
    assert case.required_sources == ["LLM"]
    assert case.required_criteria == [str(rubric.id)]
    assert case.evidence_outcome == "INSUFFICIENT_EVIDENCE"
    assert case.recommendation == "HUMAN_REVIEW_CANDIDATE"
    assert case.status == "OPEN"
    assert case.evidence_contract_version == "evidence-sufficiency-10a-v1"
    assert case.recommendation_contract_version == "human-escalation-11a-v1"
    assert "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT" in case.reason_codes
    assert assessment_calls == [{
        "submission_id": objective_records.submission.id,
        "required_sources": (EvidenceSource.LLM,),
        "required_criteria": (rubric.id,),
        "objective_run_id": None,
        "llm_run_id": run.id,
    }]
    assert recommendation_calls == [True]

    audit = get_escalation_audit_history(
        db_session,
        objective_records.assignment.id,
        case.id,
        actor=users["instructor"],
    )
    assert len(audit) == 1
    assert audit[0].event_type == "CASE_CREATED"
    assert audit[0].actor_id == users["instructor"].id
    assert objective_records.submission.status == before_status
    assert objective_records.submission.source_code == before_source
    assert not hasattr(case, "final_grade")
    assert not hasattr(case, "source_code")
    assert not hasattr(case, "prompt")


@pytest.mark.parametrize(
    ("status", "evidence_sufficient", "error_category"),
    [
        ("COMPLETED", True, None),
        ("QUEUED", False, None),
        ("FAILED", False, "PROVIDER_TIMEOUT"),
    ],
)
def test_only_human_review_candidates_create_cases(
    db_session,
    objective_records,
    users,
    case_llm_settings,
    status,
    evidence_sufficient,
    error_category,
):
    run, rubric = create_llm_evidence(
        db_session,
        objective_records,
        users,
        case_llm_settings,
        evidence_sufficient=evidence_sufficient,
        status=status,
        error_category=error_category,
    )

    with pytest.raises(GradingError, match="not eligible"):
        create_candidate(db_session, objective_records, users, run, rubric)

    assert db_session.scalar(select(func.count()).select_from(EscalationCase)) == 0
    assert db_session.scalar(select(func.count()).select_from(EscalationAuditEvent)) == 0


def test_completed_required_objective_and_llm_runs_are_both_preserved(
    db_session, objective_records, users, case_llm_settings,
):
    from app.execution.models import ExecutionResult, ExecutionStatus
    from app.services.objective_grading_service import enqueue_objective_grading
    from app.grading.worker import ObjectiveGradingWorker

    llm_run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    test_case = objective_records.add_test("sample input", "sample output")
    queued = enqueue_objective_grading(
        db_session,
        objective_records.assignment.id,
        objective_records.submission.id,
        actor=users["instructor"],
    )

    class PassingExecutor:
        def execute(self, _request, *, cancel_event=None):
            return ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                stdout=test_case.expected_output,
                exit_code=0,
            )

    objective_run = ObjectiveGradingWorker(
        db_session,
        executor=PassingExecutor(),
    ).process_run(queued.id)
    db_session.expire_all()
    objective_run = db_session.get(type(objective_run), objective_run.id)
    before_status = objective_records.submission.status

    case = create_escalation_case(
        db_session,
        objective_records.assignment.id,
        objective_records.submission.id,
        required_sources=("OBJECTIVE", "LLM"),
        required_criteria=(rubric.id,),
        objective_run_id=objective_run.id,
        llm_run_id=llm_run.id,
        actor=users["instructor"],
    )

    assert case.selected_objective_run_id == objective_run.id
    assert case.selected_llm_run_id == llm_run.id
    assert case.required_sources == ["LLM", "OBJECTIVE"]
    assert objective_records.submission.status == before_status


def test_missing_required_llm_run_and_nonrequired_criterion_do_not_escalate(
    db_session, objective_records, users, case_llm_settings,
):
    rubric = Rubric(
        assignment_id=objective_records.assignment.id,
        criterion="Synthetic explanation",
        description="Use a clear method.",
        max_marks=Decimal("5.00"),
        weight=Decimal("100.00"),
        evaluation_type=EvaluationType.LLM,
    )
    db_session.add(rubric)
    db_session.commit()
    with pytest.raises(GradingError, match="not eligible"):
        create_escalation_case(
            db_session,
            objective_records.assignment.id,
            objective_records.submission.id,
            required_sources=("LLM",),
            required_criteria=(rubric.id,),
            actor=users["instructor"],
        )
    assert db_session.scalar(select(func.count()).select_from(EscalationCase)) == 0

    run, _rubric = create_llm_evidence(
        db_session,
        objective_records,
        users,
        case_llm_settings,
        rubric=rubric,
    )
    with pytest.raises(GradingError, match="not eligible"):
        create_escalation_case(
            db_session,
            objective_records.assignment.id,
            objective_records.submission.id,
            required_sources=("LLM",),
            required_criteria=(),
            llm_run_id=run.id,
            actor=users["instructor"],
        )
    assert db_session.scalar(select(func.count()).select_from(EscalationCase)) == 0


def test_missing_run_and_ambiguous_run_selection_do_not_create_cases(
    db_session, objective_records, users, case_llm_settings,
):
    run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    with pytest.raises(GradingError, match="not eligible"):
        create_escalation_case(
            db_session,
            objective_records.assignment.id,
            objective_records.submission.id,
            required_sources=("LLM",),
            required_criteria=(rubric.id,),
            actor=users["instructor"],
        )

    run.status = "COMPLETED"
    db_session.commit()
    second = enqueue_second_completed_run(
        db_session, objective_records, users, case_llm_settings, rubric,
    )
    assert second.id != run.id
    with pytest.raises(GradingError, match="not eligible"):
        create_escalation_case(
            db_session,
            objective_records.assignment.id,
            objective_records.submission.id,
            required_sources=("LLM",),
            required_criteria=(rubric.id,),
            actor=users["instructor"],
        )
    assert db_session.scalar(select(func.count()).select_from(EscalationCase)) == 0


def enqueue_second_completed_run(db_session, records, users, settings, rubric):
    from app.services.llm_grading_service import enqueue_llm_grading

    run = enqueue_llm_grading(
        db_session,
        records.assignment.id,
        records.submission.id,
        actor=users["instructor"],
        settings=settings.model_copy(update={"temperature": 0.5}),
    )
    run.status = "COMPLETED"
    run.completed_at = datetime.now(timezone.utc)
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
        evidence=[],
        suggestions=[],
        evidence_sufficient=False,
    )]
    db_session.commit()
    db_session.expire_all()
    return db_session.get(LLMGradingRun, run.id)


def test_stale_and_cross_submission_runs_are_rejected(
    db_session, objective_records, users, case_llm_settings,
):
    run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    run.source_sha256 = "0" * 64
    db_session.commit()

    with pytest.raises(GradingError, match="stale, or incompatible"):
        create_candidate(db_session, objective_records, users, run, rubric)
    assert db_session.scalar(select(func.count()).select_from(EscalationCase)) == 0

    run.source_sha256 = hashlib.sha256(
        objective_records.submission.source_code.encode("utf-8")
    ).hexdigest()
    db_session.commit()
    other_submission = Submission(
        assignment_id=objective_records.assignment.id,
        student_id=users["student"].id,
        submission_number=2,
        source_code=objective_records.submission.source_code,
        language=objective_records.submission.language,
        status="SUBMITTED",
    )
    db_session.add(other_submission)
    db_session.commit()

    with pytest.raises(GradingError, match="stale, or incompatible"):
        create_escalation_case(
            db_session,
            objective_records.assignment.id,
            other_submission.id,
            required_sources=("LLM",),
            required_criteria=(rubric.id,),
            llm_run_id=run.id,
            actor=users["instructor"],
        )


def test_idempotent_creation_returns_one_case_and_one_audit_event(
    db_session, objective_records, users, case_llm_settings,
):
    run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    first = create_candidate(db_session, objective_records, users, run, rubric)
    second = create_candidate(db_session, objective_records, users, run, rubric)

    assert second.id == first.id
    assert db_session.scalar(select(func.count()).select_from(EscalationCase)) == 1
    assert db_session.scalar(select(func.count()).select_from(EscalationAuditEvent)) == 1


def test_database_unique_key_enforces_idempotency(
    db_session, objective_records, users, case_llm_settings,
):
    run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    case = create_candidate(db_session, objective_records, users, run, rubric)
    duplicate = EscalationCase(
        id=uuid4(),
        assignment_id=case.assignment_id,
        submission_id=case.submission_id,
        selected_llm_run_id=case.selected_llm_run_id,
        required_sources=case.required_sources,
        required_criteria=case.required_criteria,
        evidence_outcome=case.evidence_outcome,
        recommendation=case.recommendation,
        reason_codes=case.reason_codes,
        evidence_contract_version=case.evidence_contract_version,
        recommendation_contract_version=case.recommendation_contract_version,
        idempotency_key=case.idempotency_key,
        status="OPEN",
        created_by=case.created_by,
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
    assert db_session.scalar(select(func.count()).select_from(EscalationCase)) == 1


def test_case_and_audit_are_rolled_back_together_on_audit_failure(
    db_session, objective_records, users, case_llm_settings,
):
    run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    db_session.execute(text("""
        CREATE TRIGGER reject_escalation_audit
        BEFORE INSERT ON escalation_audit_events
        BEGIN
            SELECT RAISE(ABORT, 'synthetic audit failure');
        END
    """))
    db_session.commit()

    with pytest.raises(GradingError, match="conflicted"):
        create_candidate(db_session, objective_records, users, run, rubric)

    assert db_session.scalar(select(func.count()).select_from(EscalationCase)) == 0
    assert db_session.scalar(select(func.count()).select_from(EscalationAuditEvent)) == 0


def test_database_append_only_guards_reject_audit_mutation(
    db_session, objective_records, users, case_llm_settings,
):
    run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    case = create_candidate(db_session, objective_records, users, run, rubric)
    audit = db_session.scalar(select(EscalationAuditEvent).where(
        EscalationAuditEvent.escalation_case_id == case.id,
    ))
    audit.event_type = "CASE_UPDATED"

    with pytest.raises(ValueError, match="immutable"):
        db_session.flush()
    db_session.rollback()


def test_assignment_authorization_for_case_list_read_and_audit(
    db_session, objective_records, users, case_llm_settings,
):
    run, rubric = create_llm_evidence(
        db_session, objective_records, users, case_llm_settings,
    )
    case = create_candidate(db_session, objective_records, users, run, rubric)
    db_session.add(AssignmentTAMembership(
        assignment_id=objective_records.assignment.id,
        ta_id=users["ta"].id,
        granted_by=users["instructor"].id,
    ))
    db_session.commit()

    assert get_escalation_case(
        db_session, objective_records.assignment.id, case.id, actor=users["instructor"],
    ).id == case.id
    assert get_escalation_case(
        db_session, objective_records.assignment.id, case.id, actor=users["admin"],
    ).id == case.id
    assert get_escalation_case(
        db_session, objective_records.assignment.id, case.id, actor=users["ta"],
    ).id == case.id
    assert [item.id for item in list_escalation_cases(
        db_session, objective_records.assignment.id, actor=users["ta"],
    )] == [case.id]
    assert len(get_escalation_audit_history(
        db_session, objective_records.assignment.id, case.id, actor=users["admin"],
    )) == 1

    for actor in (users["student"], users["other_ta"], users["other_instructor"]):
        with pytest.raises(GradingError):
            get_escalation_case(
                db_session, objective_records.assignment.id, case.id, actor=actor,
            )
        with pytest.raises(GradingError):
            list_escalation_cases(
                db_session, objective_records.assignment.id, actor=actor,
            )

    with pytest.raises(GradingError):
        get_escalation_audit_history(
            db_session, objective_records.assignment.id, case.id, actor=users["student"],
        )


def test_invalid_evidence_declarations_are_rejected(
    db_session, objective_records, users,
):
    with pytest.raises(GradingError, match="required_sources"):
        create_escalation_case(
            db_session,
            objective_records.assignment.id,
            objective_records.submission.id,
            required_sources=(),
            required_criteria=(),
            actor=users["instructor"],
        )
    with pytest.raises(GradingError, match="unsupported evidence source"):
        create_escalation_case(
            db_session,
            objective_records.assignment.id,
            objective_records.submission.id,
            required_sources=("UNSUPPORTED",),
            required_criteria=(),
            actor=users["instructor"],
        )
