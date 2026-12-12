"""Staff-only run views. Source, provider credentials and endpoint config are private."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.llm_grading.validation import Evidence


class LLMGradingRequest(BaseModel):
    """The caller cannot override the rubric, provider or awarded marks."""

    model_config = ConfigDict(extra="forbid")


class LLMCriterionResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    criterion_id_snapshot: UUID
    position: int = Field(ge=0)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=16000)
    max_marks: Decimal = Field(gt=0)
    awarded_marks: Decimal = Field(ge=0)
    explanation: str = Field(min_length=1, max_length=4000)
    evidence: list[Evidence] = Field(min_length=1, max_length=10)
    suggestions: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(max_length=10)
    evidence_sufficient: bool


class LLMProviderAttemptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    started_at: datetime
    completed_at: datetime | None = None
    outcome: str
    error_category: str | None = None
    error_message: str | None = None
    http_status: int | None = None
    retryable: bool | None = None
    retry_after_seconds: Decimal | None = None
    request_id: str | None = None
    duration_ms: int | None = None
    token_usage: dict | None = None
    quota_snapshot: dict | None = None
    response_sha256: str | None = None


class LLMGradingRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    assignment_id: UUID
    submission_id: UUID
    status: Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED"]
    provider: str = Field(max_length=64)
    model: str = Field(max_length=255)
    prompt_version: str = Field(max_length=64)
    rubric_sha256: str = Field(min_length=64, max_length=64)
    language: str = Field(max_length=32)
    queued_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    validated_criterion_count: int = Field(ge=0)
    error_category: str | None = Field(default=None, max_length=64)
    error_message: str | None = Field(default=None, max_length=256)
    provider_request_id: str | None = Field(default=None, max_length=128)
    request_duration_ms: int | None = Field(default=None, ge=0)
    token_usage: dict | None = None
    quota_snapshot: dict | None = None
    next_attempt_at: datetime | None = None
    retry_deadline_at: datetime | None = None
    failure_kind: Literal["PROVIDER", "GRADING", "SYSTEM"] | None = None
    attempts: list[LLMProviderAttemptResponse] = Field(default_factory=list)
    adversarial_indicators: list[str] = Field(default_factory=list)
    attempt_count: int = Field(ge=0)
    llm_raw_score: Decimal | None = Field(default=None, ge=0)
    llm_maximum_score: Decimal | None = Field(default=None, gt=0)
    llm_percentage: Decimal | None = Field(default=None, ge=0, le=100)
    results: list[LLMCriterionResultResponse] = Field(default_factory=list)

    @field_validator("queued_at", "started_at", "completed_at", "next_attempt_at", "retry_deadline_at")
    @classmethod
    def normalize_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def check_score_state(self):
        scores = (self.llm_raw_score, self.llm_maximum_score, self.llm_percentage)
        if self.status == "COMPLETED":
            if any(value is None for value in scores) or self.validated_criterion_count != len(self.results) or not self.results:
                raise ValueError("Completed LLM grading requires all validated criterion results")
            if sum(item.awarded_marks for item in self.results) != self.llm_raw_score or sum(item.max_marks for item in self.results) != self.llm_maximum_score:
                raise ValueError("LLM totals must match the criterion results")
        elif any(value is not None for value in scores):
            raise ValueError("Unfinished LLM grading cannot publish a score")
        return self
