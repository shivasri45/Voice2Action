"""AI endpoints for Sarvam speech-to-text, command understanding, and text-to-speech."""

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile

from app.core.config import Settings, get_settings
from app.core.exceptions import DomainValidationError
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.schemas import CommandUnderstanding
from app.integrations.sarvam.speech_to_text import MAX_AUDIO_BYTES, TranscriptionMode
from app.schemas.ai import (
    SynthesizeSpeechRequest,
    TranscribeResponse,
    UnderstandCommandRequest,
)
from app.services.voice_service import VoiceService

router = APIRouter(prefix="/ai", tags=["ai"])

_READ_CHUNK_BYTES = 64 * 1024


def get_voice_service(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> VoiceService:
    """Dependency providing a VoiceService backed by the shared SarvamHttpClient."""
    http_client: SarvamHttpClient = request.app.state.sarvam_http_client
    return VoiceService(http_client=http_client, settings=settings)


async def _read_bounded_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an uploaded file in bounded chunks to prevent unbounded memory usage."""
    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = await upload.read(_READ_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                limit_mb = max_bytes // (1024 * 1024)
                raise DomainValidationError(
                    f"Audio file exceeds maximum allowed size of {limit_mb} MB."
                )
            chunks.append(chunk)
    finally:
        await upload.close()
    return b"".join(chunks)


@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe_audio(
    file: UploadFile = File(...),
    language_code: str | None = Form(default=None, max_length=16),
    mode: TranscriptionMode = Form(default="codemix"),
    service: VoiceService = Depends(get_voice_service),
) -> TranscribeResponse:
    """Transcribe an uploaded audio command using Sarvam Saaras."""
    audio_bytes = await _read_bounded_upload(file, MAX_AUDIO_BYTES)
    result = await service.transcribe_audio(
        audio_bytes=audio_bytes,
        filename=file.filename,
        content_type=file.content_type,
        language_code=language_code,
        mode=mode,
    )
    return TranscribeResponse(
        transcript=result.transcript,
        language_code=result.language_code,
        model=result.model,
        request_id=result.request_id,
    )


@router.post("/understand", response_model=CommandUnderstanding)
async def understand_command(
    payload: UnderstandCommandRequest,
    service: VoiceService = Depends(get_voice_service),
) -> CommandUnderstanding:
    """Analyze a natural-language command into a structured intent summary."""
    return await service.understand_command(payload.text)


@router.post(
    "/synthesize",
    responses={200: {"content": {"audio/wav": {}}}},
)
async def synthesize_speech(
    payload: SynthesizeSpeechRequest,
    service: VoiceService = Depends(get_voice_service),
) -> Response:
    """Synthesize short text into playable WAV audio using Sarvam Bulbul."""
    result = await service.synthesize_speech(
        text=payload.text,
        language_code=payload.language_code,
    )
    return Response(
        content=result.audio_bytes,
        media_type=result.media_type,
        headers={"Cache-Control": "no-store"},
    )
