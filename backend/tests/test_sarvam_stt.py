"""Tests for Sarvam Saaras speech-to-text adapter and /api/v1/ai/transcribe."""

import io
import wave
from collections.abc import Generator

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.speech_to_text import MAX_AUDIO_BYTES
from app.main import create_app


def _make_wav_bytes(duration_seconds: float = 0.5, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    num_frames = int(duration_seconds * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * num_frames)
    return buf.getvalue()


def _build_ai_test_client(
    handler: object,
    *,
    api_key: str | None = "test-sarvam-key",
    max_retries: int = 1,
) -> Generator[TestClient, None, None]:
    settings = Settings(
        app_env="test",
        log_level="WARNING",
        sarvam_api_key=SecretStr(api_key) if api_key else None,
        sarvam_max_retries=max_retries,
        sarvam_timeout_seconds=2.0,
    )
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client:
        app.state.sarvam_http_client = SarvamHttpClient(
            settings,
            transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
        )
        yield client
    app.dependency_overrides.clear()


def test_transcribe_valid_audio_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/speech-to-text"
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        return httpx.Response(
            200,
            json={
                "request_id": "req-stt-1",
                "transcript": "Har Monday subah 10 baje GitHub issues check karna",
                "language_code": "hi-IN",
            },
        )

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/transcribe",
            files={"file": ("command.wav", _make_wav_bytes(), "audio/wav")},
            data={"language_code": "hi-IN", "mode": "codemix"},
        )
    assert response.status_code == 200
    assert response.json() == {
        "transcript": "Har Monday subah 10 baje GitHub issues check karna",
        "language_code": "hi-IN",
        "model": "saaras:v4",
        "request_id": "req-stt-1",
    }


def test_transcribe_rejects_unsupported_format() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Provider should not be called for invalid format")

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/transcribe",
            files={"file": ("notes.txt", b"hello world", "text/plain")},
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_transcribe_rejects_empty_file() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Provider should not be called for empty file")

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/transcribe",
            files={"file": ("empty.wav", b"", "audio/wav")},
        )
    assert response.status_code == 422


def test_transcribe_rejects_oversized_upload() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Provider should not be called for oversized file")

    oversized = b"\x00" * (MAX_AUDIO_BYTES + 1)
    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/transcribe",
            files={"file": ("big.webm", oversized, "audio/webm")},
        )
    assert response.status_code == 422


def test_transcribe_rejects_wav_over_30_seconds() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Provider should not be called for >30s WAV")

    long_wav = _make_wav_bytes(duration_seconds=31.0, sample_rate=1000)
    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/transcribe",
            files={"file": ("long.wav", long_wav, "audio/wav")},
        )
    assert response.status_code == 422


def test_transcribe_empty_transcript_returns_502() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"transcript": "   ", "request_id": "req-empty"})

    for client in _build_ai_test_client(handler):
        response = client.post(
            "/api/v1/ai/transcribe",
            files={"file": ("cmd.wav", _make_wav_bytes(), "audio/wav")},
        )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "sarvam_invalid_response"


def test_transcribe_timeout_returns_504() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timed out")

    for client in _build_ai_test_client(handler, max_retries=1):
        response = client.post(
            "/api/v1/ai/transcribe",
            files={"file": ("cmd.wav", _make_wav_bytes(), "audio/wav")},
        )
    assert attempts == 2
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "sarvam_timeout"


def test_transcribe_missing_config_returns_503() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Provider should not be called without API key")

    for client in _build_ai_test_client(handler, api_key=None):
        response = client.post(
            "/api/v1/ai/transcribe",
            files={"file": ("cmd.wav", _make_wav_bytes(), "audio/wav")},
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "sarvam_not_configured"
