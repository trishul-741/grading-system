"""Mock HTTP transport only: these tests never call or evaluate a live model."""

from copy import deepcopy
from io import BytesIO
import json
import socket
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest

from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings, get_llm_grading_settings, validate_configuration
from app.llm_grading.errors import ProviderError
from app.llm_grading.provider import GEMINI_OPENAI_BASE_URL, OpenAICompatibleProvider, _NoRedirect, gemini_wire_schema
from app.llm_grading.validation import Evaluation


SECRET = "private-provider-key-do-not-leak"


@pytest.fixture
def settings():
    return LLMGradingSettings(
        provider="openai_compatible", model="unit-test-model", api_key=SECRET,
        base_url="https://api.openai.com/v1", temperature=0,
    )


class Response(BytesIO):
    status = 200
    headers = {"x-request-id": "request-unit-123"}


def envelope(content="{}", **overrides):
    return {"choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}, **overrides}


def transport(monkeypatch, value=None, error=None):
    captured = {}

    class Opener:
        def open(self, request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            if error:
                raise error
            return Response(json.dumps(value).encode())

    monkeypatch.setattr("app.llm_grading.provider.build_opener", lambda *_args: Opener())
    return captured


def test_adapter_single_tool_free_structured_request(monkeypatch, settings):
    captured = transport(monkeypatch, envelope())
    schema = Evaluation.model_json_schema()
    response = OpenAICompatibleProvider(settings).generate(
        [{"role": "system", "content": "private-prompt"}, {"role": "user", "content": "untrusted-source"}],
        schema=schema,
    )
    assert response.content == "{}" and response.request_id == "request-unit-123"
    assert response.usage == {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}
    request = captured["request"]
    payload = json.loads(request.data)
    assert payload["model"] == "unit-test-model"
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["strict"] is True
    assert payload["response_format"]["json_schema"]["schema"] == schema
    assert payload["max_completion_tokens"] == settings.max_output_tokens
    assert payload["temperature"] == 0 and payload["store"] is False
    assert "tools" not in payload and "functions" not in payload
    assert SECRET not in request.data.decode()
    assert captured["timeout"] == settings.timeout_seconds
    assert request.full_url == "https://api.openai.com/v1/chat/completions"


def test_gemini_simplifies_only_outbound_schema(monkeypatch, settings):
    captured = transport(monkeypatch, envelope())
    settings = settings.model_copy(update={"base_url": GEMINI_OPENAI_BASE_URL + "/"})
    schema = Evaluation.model_json_schema()
    original = deepcopy(schema)
    OpenAICompatibleProvider(settings).generate([], schema=schema)
    payload = json.loads(captured["request"].data)
    wire = payload["response_format"]["json_schema"]["schema"]
    assert "store" not in payload
    assert payload["response_format"]["json_schema"]["strict"] is True
    assert payload["max_completion_tokens"] == settings.max_output_tokens
    assert schema == original
    assert wire == gemini_wire_schema(schema)
    stripped = {"$defs", "$ref", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
                "multipleOf", "minItems", "maxItems", "minLength", "maxLength", "format", "title"}
    assert stripped.isdisjoint(set(recurse_keys(wire)))
    criterion = wire["properties"]["criteria"]["items"]
    evidence = criterion["properties"]["evidence"]["items"]
    assert wire["additionalProperties"] is criterion["additionalProperties"] is evidence["additionalProperties"] is False
    assert set(evidence["required"]) == {"kind", "line_start", "line_end", "excerpt", "description"}
    assert evidence["properties"]["kind"]["enum"] == ["DIRECT", "INTERPRETATION", "MISSING"]
    assert evidence["properties"]["line_start"]["type"] == ["integer", "null"]
    assert evidence["properties"]["excerpt"]["type"] == ["string", "null"]


def test_groq_uses_strict_rubric_schema_without_storage_parameter(monkeypatch, settings):
    captured = transport(monkeypatch, envelope())
    settings = settings.model_copy(update={
        "base_url": "https://api.groq.com/openai/v1/",
        "model": "qwen/qwen3.8-27b",
    })
    schema = Evaluation.model_json_schema()
    OpenAICompatibleProvider(settings).generate([], schema=schema)
    request = captured["request"]
    payload = json.loads(request.data)

    assert request.full_url == "https://api.groq.com/openai/v1/chat/completions"
    assert request.get_header("User-agent") == "GradeLab/1.0"
    assert payload["model"] == "qwen/qwen3.8-27b"
    assert "store" not in payload
    assert payload["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "rubric_evaluation", "strict": True, "schema": schema},
    }


def recurse_keys(node):
    for key, value in node.items():
        yield key
        if isinstance(value, dict):
            yield from recurse_keys(value)


@pytest.mark.parametrize("url", [
    "https://generativelanguage.googleapis.com/v1beta/other",
    "https://generativelanguage.googleapis.com.example.test/v1beta/openai",
])
def test_similar_endpoints_keep_original_schema(monkeypatch, settings, url):
    captured = transport(monkeypatch, envelope())
    schema = Evaluation.model_json_schema()
    OpenAICompatibleProvider(settings.model_copy(update={"base_url": url})).generate([], schema=schema)
    payload = json.loads(captured["request"].data)
    assert payload["response_format"]["json_schema"]["schema"] == schema
    assert payload["store"] is False


@pytest.mark.parametrize("ref", ["#/$defs/loop", "https://example.test/schema", "#/$defs/missing"])
def test_gemini_rejects_unsafe_or_unresolved_schema_references(ref):
    with pytest.raises(ProviderError, match="unsupported reference") as error:
        gemini_wire_schema({"$defs": {"loop": {"$ref": ref}}, "items": {"$ref": ref}})
    assert error.value.category == "PROVIDER_REQUEST"


def test_nullable_temperature_omits_unsupported_generation_setting(monkeypatch, settings):
    captured = transport(monkeypatch, envelope())
    settings = settings.model_copy(update={"temperature": None})
    OpenAICompatibleProvider(settings).generate([], schema={})
    assert "temperature" not in json.loads(captured["request"].data)


def test_environment_null_omits_temperature(monkeypatch):
    monkeypatch.setenv("LLM_GRADING_TEMPERATURE", "null")
    get_llm_grading_settings.cache_clear()
    try:
        assert get_llm_grading_settings().temperature is None
    finally:
        get_llm_grading_settings.cache_clear()


@pytest.mark.parametrize("code,category,retryable", [
    (401, "PROVIDER_AUTHENTICATION", False), (403, "PROVIDER_AUTHENTICATION", False),
    (429, "PROVIDER_RATE_LIMIT", True), (503, "PROVIDER_UNAVAILABLE", True),
    (408, "PROVIDER_TIMEOUT", True), (504, "PROVIDER_TIMEOUT", True),
    (400, "PROVIDER_REQUEST", False), (302, "PROVIDER_REQUEST", False),
])
def test_safe_provider_error_classifications(monkeypatch, settings, code, category, retryable, caplog):
    error = HTTPError("https://private-endpoint/?api_key=" + SECRET, code, SECRET, {}, BytesIO(SECRET.encode()))
    transport(monkeypatch, error=error)
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.category == category and caught.value.retryable is retryable
    assert SECRET not in str(caught.value) + caplog.text
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("header,delay,retryable", [
    ("30", 30, True), ("0.5", 0.5, True), ("60", 60, True),
    ("61", 61, True), ("86400", 86400, True),
    ("NaN", None, True), ("inf", None, True), ("-1", None, True),
    ("invalid", None, True),
])
def test_rate_limit_cooldown_is_bounded(monkeypatch, settings, header, delay, retryable):
    error = HTTPError("https://api.example.com", 429, "limited",
                      {"Retry-After": header}, BytesIO(b"private"))
    transport(monkeypatch, error=error)
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.retry_after_seconds == delay
    assert caught.value.retryable is retryable
    assert caught.value.category == "PROVIDER_RATE_LIMIT"


def test_quota_headers_are_allowlisted(monkeypatch, settings):
    monkeypatch.setattr(Response, "headers", {
        "x-ratelimit-remaining-requests": "999", "x-ratelimit-limit-requests": "1000",
        "x-ratelimit-remaining-tokens": "7000", "x-ratelimit-limit-tokens": "8000",
        "x-ratelimit-reset-requests": "23h59m1.5s", "x-ratelimit-reset-tokens": "500ms",
        "authorization": SECRET,
    })
    transport(monkeypatch, envelope())
    response = OpenAICompatibleProvider(settings).generate([], schema={})
    assert response.quota == {"remaining_requests": 999, "limit_requests": 1000,
                              "remaining_tokens": 7000, "limit_tokens": 8000,
                              "reset_requests_seconds": 86341.5, "reset_tokens_seconds": 0.5}
    assert SECRET not in json.dumps(response.quota)


def test_http_date_retry_after_is_accepted(monkeypatch, settings):
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime

    header = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=120), usegmt=True)
    error = HTTPError("https://api.example.com", 429, "limited", {"Retry-After": header}, BytesIO())
    transport(monkeypatch, error=error)
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert 118 <= caught.value.retry_after_seconds <= 120
    assert caught.value.http_status == 429


@pytest.mark.parametrize("error,category", [
    (socket.timeout(SECRET), "PROVIDER_TIMEOUT"),
    (URLError(socket.timeout(SECRET)), "PROVIDER_TIMEOUT"),
    (URLError(SECRET), "PROVIDER_UNAVAILABLE"),
    (OSError(SECRET), "PROVIDER_UNAVAILABLE"),
])
def test_network_errors_are_safe_and_retryable(monkeypatch, settings, error, category):
    transport(monkeypatch, error=error)
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.category == category and caught.value.retryable
    assert SECRET not in str(caught.value)


def test_groq_json_generation_failure_is_retryable_and_retains_safe_evidence(monkeypatch, settings):
    import hashlib

    settings = settings.model_copy(update={"base_url": "https://api.groq.com/openai/v1"})
    body = json.dumps({"error": {"code": "json_validate_failed", "failed_generation": SECRET}}).encode()
    error = HTTPError("https://api.groq.com/openai/v1/chat/completions", 400, SECRET,
                      {"x-request-id": "request-generation-1"}, BytesIO(body))
    transport(monkeypatch, error=error)
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.category == "PROVIDER_JSON_VALIDATION"
    assert caught.value.retryable
    assert caught.value.http_status == 400
    assert caught.value.request_id == "request-generation-1"
    assert caught.value.response_sha256 == hashlib.sha256(body).hexdigest()
    assert SECRET not in str(caught.value)


@pytest.mark.parametrize("body", [
    b'{"error":{"code":"invalid_request_error"}}', b"invalid JSON", b"[]",
    b'{"error":{"code":"json_validate_failed","failed_generation":"' + b"x" * 65536 + b'"}}',
])
def test_other_or_oversized_groq_request_errors_stop_without_retry(monkeypatch, settings, body):
    settings = settings.model_copy(update={"base_url": "https://api.groq.com/openai/v1"})
    error = HTTPError("https://api.groq.com/openai/v1/chat/completions", 400, SECRET, {}, BytesIO(body))
    transport(monkeypatch, error=error)
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.category == "PROVIDER_REQUEST"
    assert not caught.value.retryable
    assert SECRET not in str(caught.value)


@pytest.mark.parametrize("value,category", [
    ({}, "PROVIDER_RESPONSE"),
    (envelope(choices=[]), "PROVIDER_RESPONSE"),
    (envelope(choices=[{"finish_reason": "length", "message": {"content": "{}"}}]), "INCOMPLETE_RESPONSE"),
    (envelope(choices=[{"finish_reason": "stop", "message": {"content": None, "refusal": "private refusal"}}]), "PROVIDER_REFUSAL"),
    (envelope(choices=[{"finish_reason": "stop", "message": {"content": "{}", "tool_calls": [{"id": "x"}]}}]), "PROVIDER_RESPONSE"),
    (envelope(content="x" * (128 * 1024 + 1)), "RESPONSE_TOO_LARGE"),
])
def test_invalid_provider_envelopes_never_become_scores(monkeypatch, settings, value, category):
    transport(monkeypatch, value)
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.category == category


def test_oversized_http_envelope_is_bounded(monkeypatch, settings):
    transport(monkeypatch, {"irrelevant": "x" * (128 * 1024 * 8 + 65537)})
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.category == "RESPONSE_TOO_LARGE"


def test_response_deadline_shrinks_socket_timeout(monkeypatch, settings):
    reads = []
    class FakeSocket:
        def settimeout(self, remaining):
            reads.append(remaining)
    response = Response(json.dumps(envelope()).encode())
    response.fp = SimpleNamespace(raw=SimpleNamespace(_sock=FakeSocket()))
    monkeypatch.setattr("app.llm_grading.provider.build_opener", lambda *_args: SimpleNamespace(open=lambda *_args, **_kwargs: response))
    clock = iter([100, 101, 102, 103])
    monkeypatch.setattr("app.llm_grading.provider.time.monotonic", lambda: next(clock))
    OpenAICompatibleProvider(settings).generate([], schema={})
    assert reads == [59, 58]


def test_response_deadline_timeout_is_retryable(monkeypatch, settings):
    transport(monkeypatch, envelope())
    clock = iter([100, 161])
    monkeypatch.setattr("app.llm_grading.provider.time.monotonic", lambda: next(clock))
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.category == "PROVIDER_TIMEOUT" and caught.value.retryable


def test_usage_keeps_only_bounded_metadata_and_provider_cost(monkeypatch, settings):
    captured = envelope(usage={"prompt_tokens": True, "total_tokens": 99999999999,
                               "completion_tokens": 10, "cost": 0.01, "private": SECRET})
    transport(monkeypatch, captured)
    response = OpenAICompatibleProvider(settings).generate([], schema={})
    assert response.usage == {"completion_tokens": 10, "cost_estimate": 0.01}


def test_provider_cannot_persist_echoed_authentication_credential(monkeypatch, settings):
    transport(monkeypatch, envelope(content=json.dumps({"explanation": SECRET})))
    with pytest.raises(ProviderError) as caught:
        OpenAICompatibleProvider(settings).generate([], schema={})
    assert caught.value.category == "PROVIDER_RESPONSE"
    assert SECRET not in str(caught.value)


def test_provider_cannot_persist_authentication_as_request_id(monkeypatch, settings):
    transport(monkeypatch, envelope())
    monkeypatch.setattr(Response, "headers", {"x-request-id": SECRET})
    assert OpenAICompatibleProvider(settings).generate([], schema={}).request_id is None


def test_redirects_never_forward_source_or_authorization():
    assert _NoRedirect().redirect_request(None, None, 302, None, {}, "https://elsewhere.test") is None


@pytest.mark.parametrize("override", [
    {"provider": None}, {"provider": "invented-provider"}, {"model": None},
    {"model": "  "}, {"api_key": None}, {"api_key": " "},
    {"base_url": "http://public.example.test/v1"},
    {"base_url": "https://user:password@example.test/v1"},
    {"base_url": "https://example.test/v1?api_key=" + SECRET},
    {"base_url": "https://example.test/v1#fragment"},
    {"base_url": "https://example.test:invalid/v1"},
    {"stale_after_seconds": 60},
])
def test_configuration_fails_explicitly_without_echoing_settings(settings, override):
    invalid = settings.model_copy(update=override)
    with pytest.raises(GradingError) as caught:
        validate_configuration(invalid)
    assert caught.value.status_code == 503
    assert SECRET not in str(caught.value)


def test_loopback_http_is_explicitly_supported(settings):
    validate_configuration(settings.model_copy(update={"base_url": "http://127.0.0.1:8080/v1"}))


def test_settings_and_getter_hide_invalid_environment_inputs(monkeypatch):
    from pydantic import ValidationError
    monkeypatch.setenv("LLM_GRADING_TIMEOUT_SECONDS", SECRET)
    get_llm_grading_settings.cache_clear()
    try:
        with pytest.raises(ValidationError) as caught:
            LLMGradingSettings()
        assert SECRET not in str(caught.value)
        with pytest.raises(GradingError) as caught:
            get_llm_grading_settings()
        assert str(caught.value) == "LLM grading configuration is unavailable"
    finally:
        get_llm_grading_settings.cache_clear()
