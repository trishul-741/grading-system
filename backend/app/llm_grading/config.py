"""Operator configuration only; never accepted from grading requests."""

from functools import lru_cache
import re
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.grading.errors import GradingError


class LLMGradingSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LLM_GRADING_", extra="ignore", frozen=True,
        hide_input_in_errors=True, allow_inf_nan=False, env_parse_none_str="null",
    )

    provider: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=200)
    api_key: SecretStr | None = None
    base_url: str = Field(default="https://api.openai.com/v1", max_length=2048)
    timeout_seconds: float = Field(default=60, gt=0, le=300)
    max_output_tokens: int = Field(default=4096, ge=128, le=32768)
    temperature: float | None = Field(default=0, ge=0, le=2)
    max_attempts: int = Field(default=3, ge=1, le=5)
    validation_attempts: int = Field(default=2, ge=1, le=3)
    retry_base_seconds: float = Field(default=1, ge=0, le=10)
    retry_max_delay_seconds: float = Field(default=86400, ge=1, le=604800)
    retry_max_elapsed_seconds: float = Field(default=172800, ge=60, le=604800)
    max_response_bytes: int = Field(default=128 * 1024, ge=1024, le=1024 * 1024)
    max_source_bytes: int = Field(default=64 * 1024, ge=1, le=1024 * 1024)
    max_snapshot_bytes: int = Field(default=256 * 1024, ge=1024, le=2 * 1024 * 1024)
    max_criteria: int = Field(default=50, ge=1, le=100)
    worker_poll_seconds: float = Field(default=2, ge=0.1, le=60)
    stale_after_seconds: int = Field(default=7200, ge=60, le=86400)


def validate_configuration(settings: LLMGradingSettings) -> None:
    """Fail explicitly without falling back or echoing operator credentials."""
    if settings.provider != "openai_compatible":
        raise GradingError(503, "LLM grading requires a configured supported provider (openai_compatible)")
    if not settings.model or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:@+\-]{0,199}", settings.model):
        raise GradingError(503, "LLM grading requires an explicit model identifier")
    if not isinstance(settings.api_key, SecretStr):
        raise GradingError(503, "LLM grading provider API key is not configured")
    key = settings.api_key.get_secret_value()
    if not key.strip() or len(key) > 8192 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise GradingError(503, "LLM grading provider API key is invalid")
    try:
        endpoint = urlsplit(settings.base_url)
        local_http = endpoint.scheme == "http" and endpoint.hostname in {"localhost", "127.0.0.1", "::1"}
        valid = (endpoint.scheme == "https" or local_http) and bool(endpoint.hostname)
        valid = valid and not (endpoint.username or endpoint.password or endpoint.query or endpoint.fragment)
        valid = valid and not any(ord(c) < 33 for c in settings.base_url)
        endpoint.port  # Reject invalid port syntax as a configuration failure.
    except ValueError:
        valid = False
    if not valid:
        raise GradingError(503, "LLM grading provider endpoint is invalid; use HTTPS or loopback HTTP")
    request_budget = settings.timeout_seconds * settings.max_attempts * settings.validation_attempts
    backoff_budget = settings.validation_attempts * sum(
        60 for _ in range(settings.max_attempts - 1)
    )
    if settings.stale_after_seconds <= request_budget + backoff_budget + 30:
        raise GradingError(503, "LLM grading stale-run interval must exceed the bounded request and retry budget")


@lru_cache(maxsize=1)
def get_llm_grading_settings() -> LLMGradingSettings:
    try:
        return LLMGradingSettings()
    except ValidationError:
        raise GradingError(503, "LLM grading configuration is unavailable") from None
