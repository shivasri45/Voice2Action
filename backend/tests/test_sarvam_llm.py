"""Tests for Sarvam LLM adapter and /api/v1/ai/understand."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.exceptions import SarvamResponseValidationError
from app.integrations.sarvam.schemas import ChatMessage, CommandUnderstanding
from app.integrations.sarvam.text_generation import SarvamLLMClient
from tests.test_sarvam_stt import _build_ai_test_client


@pytest.mark.anyio
async def test_llm_generate_text_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/chat/completions"
        return httpx.Response(
            200,
            json={
                "id": "chat-1",
                "model": "sarvam-105b",
                "choices": [{"message": {"role": "assistant", "content": "Namaste!"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            },
        )

    settings = Settings(app_env="test", sarvam_api_key=SecretStr("test-key"))
    client = SarvamHttpClient(settings, transport=httpx.MockTransport(handler))
    llm = SarvamLLMClient(client, settings)
    try:
        res = await llm.generate_text([ChatMessage(role="user", content="Say hello")])
    finally:
        await client.aclose()

    assert res.text == "Namaste!"
    assert res.usage == {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}


def test_understand_command_valid_structured_output() -> None:
    expected = {
        "intent_summary": "Check GitHub issues every Monday",
        "language": "hi-IN",
        "task_description": "Retrieve open issues from GitHub repositories weekly",
        "requires_clarification": True,
        "clarification_question": "Monday ko kis samay issues check karne hain?",
    }

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chat-2",
                "choices": [
                    {"message": {"role": "assistant", "content": json.dumps(expected)}}
                ],
            },
        )

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/understand",
            json={"text": "Har Monday meri GitHub repositories ke issues check karna"},
        )
    assert response.status_code == 200
    assert response.json() == expected


@pytest.mark.anyio
async def test_llm_structured_output_retries_once_on_malformed_json() -> None:
    calls = 0
    valid_json = json.dumps(
        {
            "intent_summary": "Send Telegram alert",
            "language": "en-IN",
            "task_description": "Send an alert message to Telegram",
            "requires_clarification": False,
            "clarification_question": None,
        }
    )

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        content = "{not valid json" if calls == 1 else valid_json
        return httpx.Response(
            200,
            json={"id": f"chat-{calls}", "choices": [{"message": {"content": content}}]},
        )

    settings = Settings(app_env="test", sarvam_api_key=SecretStr("test-key"))
    http_client = SarvamHttpClient(settings, transport=httpx.MockTransport(handler))
    llm = SarvamLLMClient(http_client, settings)
    try:
        parsed, _ = await llm.generate_structured(
            [ChatMessage(role="user", content="Send alert")],
            CommandUnderstanding,
        )
    finally:
        await http_client.aclose()

    assert calls == 2
    assert parsed.intent_summary == "Send Telegram alert"


@pytest.mark.anyio
async def test_llm_structured_output_fails_after_bounded_correction() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "id": f"chat-{calls}",
                "choices": [{"message": {"content": '{"intent_summary": "missing fields"}'}}],
            },
        )

    settings = Settings(app_env="test", sarvam_api_key=SecretStr("test-key"))
    http_client = SarvamHttpClient(settings, transport=httpx.MockTransport(handler))
    llm = SarvamLLMClient(http_client, settings)
    try:
        with pytest.raises(SarvamResponseValidationError):
            await llm.generate_structured(
                [ChatMessage(role="user", content="Send alert")],
                CommandUnderstanding,
            )
    finally:
        await http_client.aclose()

    assert calls == 2


def test_understand_rejects_excessively_large_input() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Provider should not be called for oversized input")

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/understand",
            json={"text": "a" * 4001},
        )
    assert response.status_code == 422


def test_understand_auth_failure_does_not_leak_key() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "Invalid key test-sarvam-key"})

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/understand",
            json={"text": "Check GitHub issues"},
        )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "sarvam_authentication_failed"
    assert "test-sarvam-key" not in response.text


def test_understand_rate_limit_returns_429() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "Rate limit exceeded"})

    for client in _build_ai_test_client(handler, max_retries=0):
        response = client.post(
            "/api/v1/ai/understand",
            json={"text": "Check GitHub issues"},
        )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "sarvam_rate_limited"
