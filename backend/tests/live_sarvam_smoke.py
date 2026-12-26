"""Separately executable live Sarvam AI smoke test.

Run explicitly with:
  $env:RUN_LIVE_SARVAM_TESTS="1"
  $env:SARVAM_API_KEY="your-key"
  .\.venv\Scripts\pytest.exe tests/live_sarvam_smoke.py -v
"""

import io
import os
import wave

import pytest

from app.core.config import Settings
from app.integrations.sarvam.client import SarvamHttpClient
from app.services.voice_service import VoiceService

_LIVE_ENABLED = os.getenv("RUN_LIVE_SARVAM_TESTS") == "1" and bool(os.getenv("SARVAM_API_KEY"))


def _silent_wav_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 8000)
    return buf.getvalue()


@pytest.mark.skipif(
    not _LIVE_ENABLED,
    reason="Live Sarvam smoke test requires RUN_LIVE_SARVAM_TESTS=1 and SARVAM_API_KEY.",
)
@pytest.mark.anyio
async def test_live_sarvam_llm_and_tts_and_stt() -> None:
    settings = Settings()
    http_client = SarvamHttpClient(settings)
    service = VoiceService(http_client=http_client, settings=settings)
    try:
        understanding = await service.understand_command(
            "Har Monday subah 9 baje GitHub issues check karna"
        )
        assert understanding.intent_summary

        tts = await service.synthesize_speech(
            text="Aapka command samajh aa gaya hai.",
            language_code="hi-IN",
        )
        assert len(tts.audio_bytes) > 44

        # Verify STT endpoint connectivity with synthesized audio
        stt = await service.transcribe_audio(
            audio_bytes=tts.audio_bytes or _silent_wav_bytes(),
            filename="smoke.wav",
            content_type="audio/wav",
            language_code="hi-IN",
            mode="codemix",
        )
        assert stt.transcript
    finally:
        await http_client.aclose()
