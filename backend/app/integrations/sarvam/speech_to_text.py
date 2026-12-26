"""Sarvam Saaras speech-to-text adapter."""

import io
import os
import wave
from typing import Literal

from app.core.config import Settings
from app.core.exceptions import DomainValidationError
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.exceptions import SarvamResponseValidationError
from app.integrations.sarvam.schemas import SarvamTranscriptResult

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_AUDIO_DURATION_SECONDS = 30.0  # Sarvam REST /speech-to-text limit

TranscriptionMode = Literal["transcribe", "translate", "verbatim", "translit", "codemix"]

SUPPORTED_AUDIO_EXTENSIONS = frozenset(
    {
        ".wav",
        ".mp3",
        ".aac",
        ".aiff",
        ".ogg",
        ".opus",
        ".flac",
        ".mp4",
        ".m4a",
        ".amr",
        ".wma",
        ".webm",
    }
)

SUPPORTED_AUDIO_MIME_TYPES = frozenset(
    {
        "audio/wav",
        "audio/wave",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp3",
        "audio/aac",
        "audio/aiff",
        "audio/x-aiff",
        "audio/ogg",
        "audio/opus",
        "audio/flac",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/amr",
        "audio/x-ms-wma",
        "audio/webm",
        "video/webm",
    }
)


def _normalize_mime(content_type: str | None) -> str:
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def _safe_audio_filename(filename: str | None, content_type: str | None) -> str:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in SUPPORTED_AUDIO_EXTENSIONS:
        return f"upload{ext}"
    mime = _normalize_mime(content_type)
    if "wav" in mime:
        return "upload.wav"
    if "webm" in mime:
        return "upload.webm"
    if "ogg" in mime or "opus" in mime:
        return "upload.ogg"
    if "mpeg" in mime or "mp3" in mime:
        return "upload.mp3"
    if "mp4" in mime or "m4a" in mime:
        return "upload.m4a"
    return "upload.audio"


def validate_audio_payload(
    *,
    audio_bytes: bytes,
    filename: str | None,
    content_type: str | None,
) -> tuple[str, str]:
    """Validate audio size, format, and WAV duration; return (safe_filename, mime)."""
    if not audio_bytes:
        raise DomainValidationError("Uploaded audio file is empty.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise DomainValidationError(
            f"Audio file exceeds maximum allowed size of {MAX_AUDIO_BYTES // (1024 * 1024)} MB."
        )

    ext = os.path.splitext(filename or "")[1].lower()
    mime = _normalize_mime(content_type)
    if ext not in SUPPORTED_AUDIO_EXTENSIONS and mime not in SUPPORTED_AUDIO_MIME_TYPES:
        raise DomainValidationError(
            "Unsupported audio format. Supported: WAV, MP3, OGG, OPUS, WebM, M4A, FLAC, AAC."
        )

    if ext == ".wav" or mime in {"audio/wav", "audio/wave", "audio/x-wav"}:
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wav_file:
                frames = wav_file.getnframes()
                rate = wav_file.getframerate()
                if rate <= 0:
                    raise DomainValidationError("Invalid WAV sample rate.")
                duration = frames / float(rate)
                if duration <= 0:
                    raise DomainValidationError("WAV audio has zero duration.")
                if duration > MAX_AUDIO_DURATION_SECONDS:
                    raise DomainValidationError(
                        f"Audio duration ({duration:.1f}s) exceeds the 30s REST API limit."
                    )
        except wave.Error as exc:
            raise DomainValidationError("Invalid or corrupted WAV audio file.") from exc

    safe_name = _safe_audio_filename(filename, content_type)
    effective_mime = mime if mime in SUPPORTED_AUDIO_MIME_TYPES else "application/octet-stream"
    return safe_name, effective_mime


class SarvamSpeechToTextClient:
    """Adapter for Sarvam Saaras REST speech-to-text API."""

    def __init__(self, http_client: SarvamHttpClient, settings: Settings) -> None:
        self._http = http_client
        self._settings = settings

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str | None = None,
        content_type: str | None = None,
        language_code: str | None = None,
        mode: TranscriptionMode = "codemix",
    ) -> SarvamTranscriptResult:
        """Transcribe audio using Sarvam Saaras."""
        safe_name, effective_mime = validate_audio_payload(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
        )

        form_data: dict[str, str] = {
            "model": self._settings.sarvam_stt_model,
            "mode": mode,
        }
        if language_code:
            form_data["language_code"] = language_code.strip()

        payload = await self._http.request_json(
            operation="speech_to_text",
            model=self._settings.sarvam_stt_model,
            method="POST",
            path="/speech-to-text",
            allow_retry=True,
            form_data=form_data,
            files={"file": (safe_name, audio_bytes, effective_mime)},
        )

        raw_transcript = payload.get("transcript")
        if not isinstance(raw_transcript, str) or not raw_transcript.strip():
            raise SarvamResponseValidationError("Speech-to-text returned an empty transcript.")

        detected_lang = payload.get("language_code")
        request_id = payload.get("request_id")
        return SarvamTranscriptResult(
            transcript=raw_transcript.strip(),
            language_code=detected_lang if isinstance(detected_lang, str) else None,
            model=self._settings.sarvam_stt_model,
            request_id=request_id if isinstance(request_id, str) else None,
        )
