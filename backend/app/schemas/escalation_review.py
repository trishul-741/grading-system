"""Validated API contracts for Phase 11C live human review."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.reliability.evidence import DecisionOutcome, EvidenceSource
from app.reliability.human_review import HumanReviewOutcome, ReviewState


def _review_text(value: object) -> str:
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError("Text must be valid UTF-8 without NUL")
    value.encode("utf-8")
    return value


ReviewRationale = Annotated[
    str,
    BeforeValidator(_review_text),
    Field(min_length=1, max_length=4000),
]


class ReviewerAssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reviewer_id: UUID


class ReviewSubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    outcome: HumanReviewOutcome
    rationale: ReviewRationale


class ReviewSubmissionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    case_id: UUID
    reviewer_id: UUID
    selected_objective_run_id: UUID | None
    selected_llm_run_id: UUID | None
    criterion_ids: list[UUID]
    outcome: HumanReviewOutcome
    rationale: str
    decision_contract_version: str
    created_at: datetime


class EscalationCaseListItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    assignment_id: UUID
    submission_id: UUID
    evidence_outcome: DecisionOutcome
    recommendation: Literal["HUMAN_REVIEW_CANDIDATE"]
    reason_codes: list[str]
    status: Literal["OPEN"]
    review_state: ReviewState
    assigned_reviewer_id: UUID | None
    created_at: datetime


class EscalationCaseDetail(EscalationCaseListItem):
    selected_objective_run_id: UUID | None
    selected_llm_run_id: UUID | None
    required_sources: list[EvidenceSource]
    required_criteria: list[UUID]
    evidence_contract_version: str
    recommendation_contract_version: str
    created_by: UUID
    updated_at: datetime
    review_submission: ReviewSubmissionResponse | None


class ReviewAuditEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    sequence: int
    event_type: Literal[
        "CASE_CREATED",
        "ASSIGNED",
        "IN_REVIEW",
        "REVIEW_SUBMITTED",
        "RESOLVED",
    ]
    actor_id: UUID
    reviewer_id: UUID | None
    review_submission_id: UUID | None
    outcome: HumanReviewOutcome | None
    created_at: datetime
