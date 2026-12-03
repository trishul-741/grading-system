from decimal import Decimal
from uuid import uuid4

import pytest

from app.grading.enums import RunStatus, TestOutcome as Outcome
from app.models.final_grade import FinalGrade
from app.models.llm_grading import LLMCriterionResult, LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun, ObjectiveTestResult
from app.services.student_feedback_service import (
    FEEDBACK_POLICY_VERSION,
    StudentFeedbackError,
    build_student_safe_feedback,
)


def _grade(
    *,
    objective_id=None,
    llm_id=None,
    percentage=Decimal("68.00"),
    objective_counts=(2, 1, 1),
    objective_score="50",
    llm_marks=("8.00", "10.00"),
):
    assignment_id = uuid4()
    submission_id = uuid4()
    components = []
    if objective_id is not None:
        components.append({
            "source": "OBJECTIVE",
            "run_id": objective_id,
            "objective_counts": {
                "total_tests": objective_counts[0],
                "passed_tests": objective_counts[1],
                "failed_tests": objective_counts[2],
            },
            "score_percentage": objective_score,
            "private_test_id": "private-objective-id",
        })
    if llm_id is not None:
        components.append({
            "source": "LLM",
            "run_id": llm_id,
            "llm_scores": {
                "criteria": [{
                    "awarded_marks": llm_marks[0],
                    "maximum_marks": llm_marks[1],
                }],
                "private_criterion_id": "private-rubric-id",
            },
        })
    grade = FinalGrade(
        id=uuid4(),
        assignment_id=assignment_id,
        submission_id=submission_id,
        final_percentage=percentage,
        objective_run_id=objective_id,
        llm_run_id=llm_id,
        component_breakdown=components,
        evidence_snapshot={
            "outcome": "SUFFICIENT_EVIDENCE",
            "source_decisions": [
                {"source": source, "outcome": "SUFFICIENT_EVIDENCE", "failure_category": None}
                for source, selected in (
                    ("OBJECTIVE", objective_id),
                    ("LLM", llm_id),
                )
                if selected is not None
            ],
            "criterion_insufficiencies": [],
            "private_hidden_test": "hidden-test-input",
        },
        human_review_snapshot={
            "private_rationale": "Do not disclose reviewer rationale",
        },
    )
    return grade


def _objective_run(grade, *, outcomes=None):
    outcomes = outcomes or [Outcome.PASSED, Outcome.WRONG_ANSWER]
    passed = sum(outcome == Outcome.PASSED for outcome in outcomes)
    failures = {
        Outcome.WRONG_ANSWER,
        Outcome.COMPILE_ERROR,
        Outcome.RUNTIME_ERROR,
        Outcome.TIMEOUT,
        Outcome.MEMORY_LIMIT,
        Outcome.OUTPUT_LIMIT,
    }
    failed = sum(outcome in failures for outcome in outcomes)
    component = next(item for item in grade.component_breakdown if item["source"] == "OBJECTIVE")
    return ObjectiveGradingRun(
        id=grade.objective_run_id,
        assignment_id=grade.assignment_id,
        submission_id=grade.submission_id,
        status=RunStatus.COMPLETED,
        total_tests=len(outcomes),
        passed_tests=passed,
        failed_tests=failed,
        correctness_percentage=Decimal(component["score_percentage"]),
        results=[
            ObjectiveTestResult(
                test_case_id_snapshot=uuid4(),
                position=index,
                visibility="HIDDEN",
                input_data="private-input",
                expected_output="private-expected",
                actual_output="private-output",
                stderr="private-stderr",
                outcome=outcome,
            )
            for index, outcome in enumerate(outcomes)
        ],
    )


def _llm_run(grade):
    component = next(item for item in grade.component_breakdown if item["source"] == "LLM")
    criterion = component["llm_scores"]["criteria"][0]
    score = Decimal(criterion["awarded_marks"])
    maximum = Decimal(criterion["maximum_marks"])
    run = LLMGradingRun(
        id=grade.llm_run_id,
        assignment_id=grade.assignment_id,
        submission_id=grade.submission_id,
        status="COMPLETED",
        validated_criterion_count=1,
        llm_raw_score=score,
        llm_maximum_score=maximum,
        llm_percentage=score / maximum * Decimal("100"),
    )
    run.results = [
        LLMCriterionResult(
            criterion_id_snapshot=uuid4(),
            position=0,
            name="private criterion",
            max_marks=maximum,
            awarded_marks=score,
            explanation="<script>untrusted generated text</script>",
            evidence=[{"excerpt": "private source excerpt"}],
            suggestions=["untrusted recommendation"],
            evidence_sufficient=True,
        )
    ]
    return run


@pytest.mark.parametrize(
    ("objective", "llm", "percentage", "objective_counts", "objective_score", "llm_marks"),
    [
        (True, False, Decimal("0.00"), (2, 0, 2), "0", ("8.00", "10.00")),
        (False, True, Decimal("100.00"), (2, 1, 1), "50", ("10.00", "10.00")),
        (True, True, Decimal("68.00"), (2, 1, 1), "50", ("8.00", "10.00")),
    ],
    ids=["objective-zero", "llm-maximum", "combined"],
)
def test_feedback_is_deterministic_and_bound_to_selected_runs(
    objective,
    llm,
    percentage,
    objective_counts,
    objective_score,
    llm_marks,
):
    objective_id = uuid4() if objective else None
    llm_id = uuid4() if llm else None
    grade = _grade(
        objective_id=objective_id,
        llm_id=llm_id,
        percentage=percentage,
        objective_counts=objective_counts,
        objective_score=objective_score,
        llm_marks=llm_marks,
    )
    feedback = build_student_safe_feedback(
        grade,
        objective_run=(
            _objective_run(
                grade,
                outcomes=[Outcome.PASSED] * objective_counts[1]
                + [Outcome.WRONG_ANSWER] * objective_counts[2],
            )
            if objective else None
        ),
        llm_run=_llm_run(grade) if llm else None,
    )

    assert feedback.final_grade_id == grade.id
    assert feedback.assignment_id == grade.assignment_id
    assert feedback.submission_id == grade.submission_id
    assert feedback.objective_run_id == objective_id
    assert feedback.llm_run_id == llm_id
    assert feedback.final_percentage == percentage
    assert feedback.summary == f"Final grade: {percentage:.2f}%."
    assert feedback.policy_version == FEEDBACK_POLICY_VERSION
    if objective:
        assert feedback.objective_summary is not None
        assert feedback.objective_summary.summary == (
            f"Automated tests: {objective_counts[1]} passed, "
            f"{objective_counts[2]} failed out of {objective_counts[0]}."
        )
    else:
        assert feedback.objective_summary is None


def test_feedback_omits_raw_test_details_llm_text_and_private_review_data():
    grade = _grade(objective_id=uuid4(), llm_id=uuid4())
    feedback = build_student_safe_feedback(
        grade,
        objective_run=_objective_run(grade),
        llm_run=_llm_run(grade),
    )
    rendered = repr(feedback)

    for private_value in (
        "private-objective-id",
        "private-rubric-id",
        "private-input",
        "private-expected",
        "private-output",
        "private-stderr",
        "untrusted generated text",
        "untrusted recommendation",
        "private source excerpt",
        "Do not disclose reviewer rationale",
        "hidden-test-input",
    ):
        assert private_value not in rendered
    assert "<script>" not in rendered


def test_feedback_rejects_missing_or_mismatched_selected_run():
    grade = _grade(objective_id=uuid4())

    with pytest.raises(StudentFeedbackError, match="missing or incompatible"):
        build_student_safe_feedback(grade, objective_run=None, llm_run=None)

    wrong_run = _objective_run(grade)
    wrong_run.id = uuid4()
    with pytest.raises(StudentFeedbackError, match="missing or incompatible"):
        build_student_safe_feedback(grade, objective_run=wrong_run, llm_run=None)


def test_feedback_uses_finalized_snapshot_without_reassessing_later_run_changes():
    grade = _grade(objective_id=uuid4())
    run = _objective_run(grade)
    run.status = RunStatus.INCOMPLETE
    run.results[0].outcome = Outcome.SYSTEM_ERROR

    feedback = build_student_safe_feedback(grade, objective_run=run, llm_run=None)

    assert feedback.objective_summary is not None
    assert feedback.objective_summary.summary == "Automated tests: 1 passed, 1 failed out of 2."
    assert "infrastructure" not in feedback.objective_summary.summary.lower()


def test_feedback_rejects_missing_objective_snapshot_counts():
    grade = _grade(objective_id=uuid4())
    grade.component_breakdown[0]["objective_counts"] = {}

    with pytest.raises(StudentFeedbackError, match="snapshot is incomplete or inconsistent"):
        build_student_safe_feedback(
            grade,
            objective_run=_objective_run(grade),
            llm_run=None,
        )


def test_feedback_rejects_missing_evidence_and_unselected_runs():
    grade = _grade(objective_id=uuid4())
    grade.evidence_snapshot = {"outcome": "INSUFFICIENT_EVIDENCE"}
    with pytest.raises(StudentFeedbackError, match="insufficient"):
        build_student_safe_feedback(grade, objective_run=_objective_run(grade), llm_run=None)

    grade = _grade(objective_id=uuid4())
    unexpected_run = LLMGradingRun(id=uuid4())
    with pytest.raises(StudentFeedbackError, match="Unexpected LLM"):
        build_student_safe_feedback(
            grade,
            objective_run=_objective_run(grade),
            llm_run=unexpected_run,
        )


def test_feedback_rejects_operational_or_insufficient_finalized_evidence():
    grade = _grade(objective_id=uuid4())
    grade.evidence_snapshot["source_decisions"][0]["outcome"] = "OPERATIONAL_FAILURE"
    grade.evidence_snapshot["source_decisions"][0]["failure_category"] = "INFRASTRUCTURE"

    with pytest.raises(StudentFeedbackError, match="unsupported outcomes"):
        build_student_safe_feedback(
            grade,
            objective_run=_objective_run(grade),
            llm_run=None,
        )


def test_feedback_rejects_inconsistent_component_snapshot():
    grade = _grade(objective_id=uuid4())
    grade.component_breakdown[0]["run_id"] = uuid4()

    with pytest.raises(StudentFeedbackError, match="selection is inconsistent"):
        build_student_safe_feedback(
            grade,
            objective_run=_objective_run(grade),
            llm_run=None,
        )


@pytest.mark.parametrize("percentage", [Decimal("-0.01"), Decimal("100.01"), Decimal("1.234")])
def test_feedback_rejects_invalid_final_percentage(percentage):
    grade = _grade(percentage=percentage)
    with pytest.raises(StudentFeedbackError, match="percentage is invalid"):
        build_student_safe_feedback(grade, objective_run=None, llm_run=None)
