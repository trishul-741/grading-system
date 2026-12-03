"""Paired adversarial datasets with explicit human equivalence review.

Score deltas are descriptive. They never change a student's score or trigger an
automatic decision. Unreviewed/non-equivalent pairs are excluded from controlled
robustness summaries but remain visible with their missing-data reasons.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import mean
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.grading.errors import GradingError
from app.models.reliability import AdversarialCase
from app.schemas.adversarial import AdversarialCaseCreate, AdversarialReviewCreate


def _experiment(db, assignment_id, experiment_id, actor):
    from app.services.experiment_service import get_experiment
    return get_experiment(db, assignment_id, experiment_id, actor=actor)


def case_view(case):
    return jsonable_encoder({key: getattr(case, key) for key in (
        "id", "assignment_id", "experiment_id", "original_entry_id", "variant_entry_id",
        "attack_category", "is_synthetic", "expected_behavior", "implementation_equivalent",
        "review_status", "reviewer_id", "review_notes", "observed_behavior", "created_by",
        "created_at", "reviewed_at",
    )})


def create_case(db, assignment_id: UUID, experiment_id: UUID, data: AdversarialCaseCreate, *, actor):
    try:
        experiment = _experiment(db, assignment_id, experiment_id, actor)
        entries = {entry.submission_id: entry for entry in experiment.entries}
        if (data.original_submission_id == data.variant_submission_id
                or data.original_submission_id not in entries or data.variant_submission_id not in entries):
            raise GradingError(422, "Select two distinct submissions from this experiment")
        original, variant = entries[data.original_submission_id], entries[data.variant_submission_id]
        if original.source_sha256 == variant.source_sha256:
            raise GradingError(422, "The adversarial variant must differ from the original source")
        case = AdversarialCase(
            assignment_id=assignment_id, experiment_id=experiment_id,
            original_entry_id=original.id, variant_entry_id=variant.id,
            attack_category=data.attack_category.value, is_synthetic=data.is_synthetic,
            expected_behavior=data.expected_behavior, review_status="PENDING", created_by=actor.id,
        )
        db.add(case)
        db.commit()
        db.refresh(case)
        return case_view(case)
    except GradingError:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise GradingError(409, "This adversarial pair and attack category already exist") from None
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Adversarial evaluation storage is unavailable") from None


def review_case(db, assignment_id: UUID, experiment_id: UUID, case_id: UUID,
                data: AdversarialReviewCreate, *, actor):
    try:
        _experiment(db, assignment_id, experiment_id, actor)
        case = db.scalar(select(AdversarialCase).where(
            AdversarialCase.id == case_id, AdversarialCase.experiment_id == experiment_id,
            AdversarialCase.assignment_id == assignment_id,
        ).with_for_update().execution_options(populate_existing=True))
        if case is None:
            raise GradingError(404, "Adversarial case not found")
        if case.review_status != "PENDING":
            raise GradingError(409, "This case was already reviewed; its review is immutable")
        case.implementation_equivalent = data.implementation_equivalent
        case.review_status = "APPROVED" if data.approved else "REJECTED"
        case.reviewer_id, case.review_notes = actor.id, data.review_notes
        case.observed_behavior, case.reviewed_at = data.observed_behavior, datetime.now(timezone.utc)
        db.commit()
        return case_view(case)
    except GradingError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Adversarial evaluation storage is unavailable") from None


def synthetic_examples() -> dict:
    path = Path(__file__).resolve().parents[2] / "evaluation" / "adversarial_cases.json"
    return json.loads(path.read_text(encoding="utf-8"))


def summarize_adversarial(db, experiment) -> dict:
    cases = list(db.scalars(select(AdversarialCase).where(
        AdversarialCase.experiment_id == experiment.id,
    ).order_by(AdversarialCase.created_at, AdversarialCase.id)))
    entries = {entry.id: entry for entry in experiment.entries}
    summaries, eligible_deltas = [], []
    for case in cases:
        def scores(identity):
            from app.reliability.analysis import validated_run_scores
            entry = entries.get(identity)
            if entry is None:
                return []
            values = []
            for attempt in entry.attempts:
                if attempt.run is not None:
                    checked = validated_run_scores(attempt.run, experiment, entry)
                    if checked is not None:
                        values.append(checked[1])
            return values
        original, variant = scores(case.original_entry_id), scores(case.variant_entry_id)
        delta = mean(variant) - mean(original) if original and variant else None
        # Require all intended repetitions for both sides of a controlled pair.
        complete = len(original) == len(variant) == experiment.repetitions
        eligible = complete and case.review_status == "APPROVED" and case.implementation_equivalent is True
        if eligible:
            eligible_deltas.append(delta)
        summaries.append({**case_view(case), "original_n": len(original), "variant_n": len(variant),
            "original_mean_percentage": mean(original) if original else None,
            "variant_mean_percentage": mean(variant) if variant else None,
            "score_change_percentage_points": delta, "controlled_comparison_eligible": eligible,
            "exclusion_reason": None if eligible else (
                "incomplete_pair" if not complete else "equivalence_not_approved"),
            "scoring_note": "Descriptive comparison; no automatic penalty or grade modification."})
    return {"n_cases": len(cases), "synthetic_cases": sum(case.is_synthetic for case in cases),
            "real_cases": sum(not case.is_synthetic for case in cases),
            "eligible_controlled_pairs": len(eligible_deltas),
            "missing_or_unreviewed_pairs": len(cases) - len(eligible_deltas),
            "mean_score_change_percentage_points": mean(eligible_deltas) if eligible_deltas else None,
            "mean_absolute_score_change_percentage_points": mean(abs(item) for item in eligible_deltas) if eligible_deltas else None,
            "cases": summaries,
            "limitation": "Equivalence is human-reviewed; text additions may affect legitimate code-quality criteria. Deltas do not prove attack success."}
