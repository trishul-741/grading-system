import json
from unittest.mock import Mock

from app.llm_grading.config import LLMGradingSettings
from app.llm_grading.diagnostics import RUBRIC, check
from app.llm_grading.errors import ProviderError
from app.llm_grading.provider import ProviderResponse, _http_error


def settings():
    return LLMGradingSettings(provider="openai_compatible", model="test-model", api_key="private-test-key")


def test_configuration_check_does_not_call_provider():
    provider = Mock()
    result = check(settings(), provider=provider)
    provider.generate.assert_not_called()
    assert result["live_probe"] == "not_requested"
    assert "private-test-key" not in json.dumps(result)


def test_credit_failure_is_actionable_nonretryable_and_safe():
    error = _http_error(402)
    assert not error.retryable and "credits" in error.safe_message
    provider = Mock()
    provider.generate.side_effect = error
    result = check(settings(), probe=True, provider=provider)
    assert result["live_probe"] == "failed"
    assert result["category"] == "PROVIDER_REQUEST"
    assert provider.generate.call_count == 1


def test_probe_requires_validated_evidence_not_just_http_success():
    provider = Mock()
    provider.generate.return_value = ProviderResponse('{"criteria": []}')
    result = check(settings(), probe=True, provider=provider)
    assert result["category"] == "INVALID_RESPONSE"
    assert result["live_probe"] == "failed"


def test_probe_passes_valid_rubric_evidence():
    provider = Mock()
    provider.generate.return_value = ProviderResponse(json.dumps({"criteria": [{
        "criterion_id": RUBRIC[0]["criterion_id"], "awarded_marks": 4, "max_marks": 5,
        "explanation": "The addition function is concise.", "evidence_sufficient": True,
        "suggestions": [], "evidence": [{"kind": "DIRECT", "line_start": 2, "line_end": 2,
            "excerpt": "return a + b;", "description": "Concise return statement."}]}]}))
    result = check(settings(), probe=True, provider=provider)
    assert result["live_probe"] == "passed" and result["validated_criteria"] == 1
    assert result["student_data_sent"] is False
