"""Human-only annotation contracts; model outputs use a different API/schema."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from app.llm_grading.validation import Score


def _text(value):
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError("Text must be valid UTF-8 without NUL")
    value.encode("utf-8")
    return value


Rationale = Annotated[str, BeforeValidator(_text), Field(max_length=2000)]


class HumanCriterionGrade(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    criterion_id: UUID
    awarded_marks: Score
    rationale: Rationale = ""


class HumanEvaluationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    criteria: list[HumanCriterionGrade] = Field(min_length=1, max_length=100)
    rationale: Annotated[str, BeforeValidator(_text), Field(max_length=4000)] = ""
    status: Literal["SUBMITTED", "ADJUDICATED"] = "SUBMITTED"
    supersedes_id: UUID | None = None
    adjudicates_ids: list[UUID] = Field(default_factory=list, max_length=20)


class HumanCriterionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    criterion_id_snapshot: UUID
    name: str
    description: str | None
    max_marks: Decimal
    awarded_marks: Decimal
    rationale: str


class HumanEvaluationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    assignment_id: UUID
    submission_id: UUID
    experiment_id: UUID
    experiment_submission_id: UUID
    evaluator_id: UUID
    version: int
    status: Literal["SUBMITTED", "ADJUDICATED"]
    source_sha256: str
    rubric_sha256: str
    rationale: str
    created_at: datetime
    supersedes_id: UUID | None
    adjudicates_ids: list[UUID]
    results: list[HumanCriterionResponse]

    @field_validator("created_at")
    @classmethod
    def normalize_utc(cls, value):
        return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).astimezone(timezone.utc)


class AnnotationContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_id: UUID
    experiment_submission_id: UUID
    assignment_id: UUID
    submission_id: UUID
    source_code: str
    source_sha256: str
    rubric_sha256: str
    rubric_snapshot: list[dict]
    assignment_snapshot: dict
    instructions: str
