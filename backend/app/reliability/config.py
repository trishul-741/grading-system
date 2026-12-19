"""Versioned, credential-free generation snapshots used by controlled runs."""

from pydantic import ValidationError

from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings, validate_configuration


GENERATION_CONFIG_VERSION = "generation-v1"
_CONFIG_FIELDS = set(LLMGradingSettings.model_fields) - {"api_key"}
_LEGACY_DEFAULTS = {"retry_max_delay_seconds": 86400, "retry_max_elapsed_seconds": 172800}


def generation_snapshot(settings: LLMGradingSettings) -> dict:
    validate_configuration(settings)
    return {"schema_version": GENERATION_CONFIG_VERSION,
            **settings.model_dump(mode="json", exclude={"api_key"})}


def settings_for_snapshot(snapshot: dict, runtime: LLMGradingSettings) -> LLMGradingSettings:
    """Use the frozen model/settings with only the runtime transport credential.

    A snapshot can never redirect that credential to another endpoint or provider.
    Operators must retain the experiment endpoint while queued jobs are pending.
    """
    try:
        if isinstance(snapshot, dict):
            snapshot = {**_LEGACY_DEFAULTS, **snapshot}
        if (not isinstance(snapshot, dict)
                or set(snapshot) != _CONFIG_FIELDS | {"schema_version"}
                or snapshot["schema_version"] != GENERATION_CONFIG_VERSION
                or snapshot["provider"] != runtime.provider
                or snapshot["base_url"] != runtime.base_url):
            raise ValueError("Incompatible generation snapshot")
        values = {key: snapshot[key] for key in _CONFIG_FIELDS}
        settings = LLMGradingSettings(**values, api_key=runtime.api_key)
        validate_configuration(settings)
        return settings
    except (ValueError, TypeError, ValidationError, GradingError):
        raise GradingError(503, "Frozen generation configuration is unavailable or incompatible with the worker") from None
