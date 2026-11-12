"""Controlled experiments accept configuration, never model-produced marks."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.llm_grading import LLMGradingRunResponse


class GenerationOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, ge=128, le=32768)
    timeout_seconds: float | None = Field(default=None, gt=0, le=300)
    max_attempts: int | None = Field(default=None, ge=1, le=5)
    validation_attempts: int | None = Field(default=None, ge=1, le=3)
    retry_base_seconds: float | None = Field(default=None, ge=0, le=10)

    @model_validator(mode="after")
    def null_only_temperature(self):
        for name in self.model_fields_set - {"temperature"}:
            if getattr(self, name) is None:
                raise ValueError("Only temperature may explicitly be null")
        return self


class PricingConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    input_per_million: Decimal = Field(ge=0, le=1000000, max_digits=18, decimal_places=8)
    output_per_million: Decimal = Field(ge=0, le=1000000, max_digits=18, decimal_places=8)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class AnalysisConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    tolerance_percentage_points: float = Field(default=5, ge=0, le=100)
    ordinal_boundaries: list[float] | None = Field(default=None, min_length=1, max_length=20)
    bootstrap_samples: int = Field(default=1000, ge=200, le=5000)
    bootstrap_seed: int = Field(default=0, ge=0, le=2**31 - 1)

    @field_validator("ordinal_boundaries")
    @classmethod
    def ordered_categories(cls, value):
        if value is not None and (any(not 0 < item < 100 for item in value)
                                  or value != sorted(set(value))):
            raise ValueError("Ordinal boundaries must increase strictly between 0 and 100")
        return value


class ExperimentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    hypothesis: str = Field(min_length=1, max_length=4000)
    submission_ids: list[UUID] = Field(min_length=1, max_length=100)
    repetitions: int = Field(default=5, ge=1, le=50)
    generation_settings: GenerationOverrides = Field(default_factory=GenerationOverrides)
    pricing: PricingConfiguration | None = None
    analysis_config: AnalysisConfiguration = Field(default_factory=AnalysisConfiguration)

    @field_validator("name", "description", "hypothesis")
    @classmethod
    def safe_text(cls, value):
        if value is not None:
            if "\x00" in value:
                raise ValueError("Invalid text")
            value.encode("utf-8")
        return value

    @field_validator("submission_ids")
    @classmethod
    def distinct_submissions(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Selected submissions must be distinct")
        return value


class ExperimentAttemptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repetition_index: int
    status: Literal["PENDING", "ENQUEUED", "COMPLETED", "FAILED", "CANCELLED"]
    run_id: UUID | None
    error_category: str | None


class ExperimentSubmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    submission_id: UUID
    position: int
    source_sha256: str
    objective_run_id_snapshot: UUID | None
    attempts: list[ExperimentAttemptResponse]


class ExperimentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    assignment_id: UUID
    name: str
    description: str | None
    hypothesis: str
    created_by: UUID
    provider: str
    model: str
    prompt_version: str
    generation_config: dict
    repetitions: int
    status: Literal["DRAFT", "RUNNING", "COMPLETED", "COMPLETED_WITH_FAILURES", "CANCELLED"]
    rubric_snapshot: list[dict]
    rubric_sha256: str
    assignment_snapshot: dict
    pricing: dict | None
    analysis_config: dict
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    entries: list[ExperimentSubmissionResponse]


class ExperimentResultsResponse(BaseModel):
    experiment: ExperimentResponse
    runs: list[LLMGradingRunResponse]
