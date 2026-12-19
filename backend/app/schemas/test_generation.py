from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.enums import TestCategory


class TestGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID = Field(default_factory=uuid4)
    count: int = Field(default=5, ge=1, le=10, strict=True)
    categories: list[TestCategory] = Field(default_factory=lambda: [TestCategory.NORMAL, TestCategory.EDGE, TestCategory.BOUNDARY], min_length=1, max_length=5)
    instructions: str = Field(default="", max_length=2000)


class GeneratedTestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: str = Field(min_length=1, max_length=16384)
    category: TestCategory


class GeneratedTestInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tests: list[GeneratedTestInput] = Field(min_length=1, max_length=10)


class TestGenerationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    assignment_id: UUID
    status: str
    prompt_version: str
    attempt_count: int
    attempts: list[dict]
    generated_test_ids: list[UUID]
    skipped_duplicates: int
    error_category: str | None
    error_message: str | None
    failure_kind: str | None
    queued_at: datetime
    completed_at: datetime | None
    next_attempt_at: datetime | None
