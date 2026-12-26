"""Tests for Sarvam Bulbul text-to-speech and VoiceService coordination."""

import base64
import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.sarvam.client import SarvamHttpClient
from app.services.voice_service import VoiceService
from tests.test_sarvam_stt import _build_ai_test_client, _make_wav_bytes


def test_synthesize_valid_audio_success() -> None:
    fake_wav = b"RIFF\x24\x00\x00\x00WAVEfmt "
    encoded = base64.b64encode(fake_wav).decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/text-to-speech"
        return httpx.Response(
            200,
            json={"request_id": "tts-1", "audios": [encoded]},
        )

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/synthesize",
            json={"text": "Aapka command samajh aa gaya hai.", "language_code": "hi-IN"},
        )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/wav")
    assert response.content == fake_wav


def test_synthesize_rejects_invalid_language_code() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Provider should not be called for invalid language")

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/synthesize",
            json={"text": "Hello", "language_code": "xx-YY"},
        )
    assert response.status_code == 422


def test_synthesize_rejects_excessive_text_length() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Provider should not be called for excessive text")

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/synthesize",
            json={"text": "x" * 2501, "language_code": "hi-IN"},
        )
    assert response.status_code == 422


def test_synthesize_corrupted_base64_returns_502() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"request_id": "tts-bad", "audios": ["!!!not-valid-base64!!!"]},
        )

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/synthesize",
            json={"text": "Namaste", "language_code": "hi-IN"},
        )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "sarvam_invalid_response"


def test_synthesize_provider_failure_returns_502() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "upstream failure"})

    for client in _build_ai_test_client(handler, max_retries=0):
        response = client.post(
            "/api/v1/ai/synthesize",
            json={"text": "Namaste", "language_code": "hi-IN"},
        )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "sarvam_provider_error"


@pytest.mark.anyio
async def test_voice_service_preserves_intermediate_results_if_tts_fails() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/speech-to-text":
            return httpx.Response(
                200,
                json={"transcript": "Check GitHub issues", "language_code": "en-IN"},
            )
        if request.url.path == "/v2/chat/completions":
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "intent_summary": "Check GitHub issues",
                                        "language": "en-IN",
                                        "task_description": "List open GitHub issues",
                                        "requires_clarification": False,
                                        "clarification_question": None,
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        return httpx.Response(503, json={"error": "TTS unavailable"})

    settings = Settings(
        app_env="test",
        sarvam_api_key=SecretStr("test-key"),
        sarvam_max_retries=0,
    )
    http_client = SarvamHttpClient(settings, transport=httpx.MockTransport(handler))
    service = VoiceService(http_client=http_client, settings=settings)
    try:
        result = await service.process_voice_command(
            audio_bytes=_make_wav_bytes(),
            filename="cmd.wav",
            content_type="audio/wav",
            include_audio_feedback=True,
        )
    finally:
        await http_client.aclose()

    assert result.transcript.transcript == "Check GitHub issues"
    assert result.understanding.intent_summary == "Check GitHub issues"
    assert result.audio is None
    assert result.tts_error is not None
