"""Sarvam Bulbul text-to-speech adapter."""

import base64
import binascii

from app.core.config import Settings
from app.core.exceptions import DomainValidationError
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.exceptions import SarvamResponseValidationError
from app.integrations.sarvam.schemas import SarvamTTSResult

MAX_TTS_TEXT_LENGTH = 2500

SUPPORTED_TTS_LANGUAGES = frozenset(
    {
        "hi-IN",
        "en-IN",
        "bn-IN",
        "ta-IN",
        "te-IN",
        "gu-IN",
        "kn-IN",
        "ml-IN",
        "mr-IN",
        "pa-IN",
        "od-IN",
    }
)


class SarvamTextToSpeechClient:
    """Adapter for Sarvam Bulbul REST text-to-speech API."""

    def __init__(self, http_client: SarvamHttpClient, settings: Settings) -> None:
        self._http = http_client
        self._settings = settings

    async def synthesize(
        self,
        *,
        text: str,
        language_code: str = "hi-IN",
        speaker: str | None = None,
    ) -> SarvamTTSResult:
        """Synthesize short text into playable WAV audio bytes."""
        cleaned_text = text.strip()
        if not cleaned_text:
            raise DomainValidationError("Text for speech synthesis cannot be empty.")
        if len(cleaned_text) > MAX_TTS_TEXT_LENGTH:
            raise DomainValidationError(
                f"Text exceeds maximum TTS length of {MAX_TTS_TEXT_LENGTH} characters."
            )

        cleaned_lang = language_code.strip()
        if cleaned_lang not in SUPPORTED_TTS_LANGUAGES:
            raise DomainValidationError(
                f"Unsupported TTS language_code '{cleaned_lang}'. "
                f"Supported: {sorted(SUPPORTED_TTS_LANGUAGES)}"
            )

        selected_speaker = (speaker or self._settings.sarvam_tts_speaker).strip()

        payload = await self._http.request_json(
            operation="text_to_speech",
            model=self._settings.sarvam_tts_model,
            method="POST",
            path="/text-to-speech",
            allow_retry=True,
            json_body={
                "text": cleaned_text,
                "target_language_code": cleaned_lang,
                "model": self._settings.sarvam_tts_model,
                "speaker": selected_speaker,
            },
        )

        audios = payload.get("audios")
        if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
            raise SarvamResponseValidationError(
                "Text-to-speech response did not contain audio data."
            )

        try:
            audio_bytes = base64.b64decode(audios[0], validate=True)
        except (binascii.Error, ValueError) as exc:
            raise SarvamResponseValidationError(
                "Text-to-speech response contained corrupted base64 audio."
            ) from exc

        if not audio_bytes:
            raise SarvamResponseValidationError(
                "Text-to-speech response decoded to empty audio."
            )

        request_id = payload.get("request_id")
        return SarvamTTSResult(
            audio_bytes=audio_bytes,
            media_type="audio/wav",
            model=self._settings.sarvam_tts_model,
            request_id=request_id if isinstance(request_id, str) else None,
        )
