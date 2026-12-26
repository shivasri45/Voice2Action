# Voice2Action — Sarvam AI Integration (Phase 2)

## Official Documentation & Verified Models

All endpoints, headers, limits, and model identifiers were verified against [Sarvam AI Documentation](https://docs.sarvam.ai/):

| Capability | Model Identifier | Endpoint | Auth Header |
| :--- | :--- | :--- | :--- |
| Speech-to-Text (Saaras) | `saaras:v4` | `POST https://api.sarvam.ai/speech-to-text` | `api-subscription-key` |
| LLM Chat & Structured Output | `sarvam-105b` | `POST https://api.sarvam.ai/v2/chat/completions` | `api-subscription-key` |
| Text-to-Speech (Bulbul) | `bulbul:v3` (speaker `shubh`) | `POST https://api.sarvam.ai/text-to-speech` | `api-subscription-key` |

## Configuration

Set the following environment variables in `backend/.env` (never commit `.env`):

```env
SARVAM_API_KEY=
SARVAM_BASE_URL=https://api.sarvam.ai
SARVAM_STT_MODEL=saaras:v4
SARVAM_LLM_MODEL=sarvam-105b
SARVAM_TTS_MODEL=bulbul:v3
SARVAM_TTS_SPEAKER=shubh
SARVAM_TIMEOUT_SECONDS=30
SARVAM_MAX_RETRIES=2
```

- `SARVAM_API_KEY` is optional at server startup so health checks, workflow CRUD, and Phase 1 tests run without credentials.
- Calling `/api/v1/ai/*` without a configured key returns HTTP `503` (`sarvam_not_configured`).

## Integration Architecture

- `app/integrations/sarvam/client.py`: Shared `httpx.AsyncClient` managed by FastAPI lifespan, injecting `api-subscription-key`, enforcing connect/read timeouts, bounded exponential backoff + jitter retries (for eligible 429/5xx/network errors), and structured observability logs.
- `app/integrations/sarvam/speech_to_text.py`: `SarvamSpeechToTextClient` validating audio size (<= 10 MB), supported formats (WAV, MP3, OGG, OPUS, WebM, M4A, FLAC, AAC, etc.), and WAV duration (<= 30s REST limit). Defaults to `codemix` mode for Hindi/English/Hinglish commands.
- `app/integrations/sarvam/text_generation.py`: `SarvamLLMClient` providing `generate_text` and `generate_structured` using Sarvam V2 `response_format: json_schema` (`strict: true`) with Pydantic validation and at most one bounded correction attempt.
- `app/integrations/sarvam/text_to_speech.py`: `SarvamTextToSpeechClient` validating text length (1..2500 chars) and BCP-47 language codes (`hi-IN`, `en-IN`, etc.), decoding base64 `audios[0]` into `audio/wav`.
- `app/services/voice_service.py`: `VoiceService` coordinating independent and chained `Audio -> STT -> LLM -> optional TTS` flows without discarding intermediate results if TTS fails.

## API Endpoints

- `POST /api/v1/ai/transcribe`: Multipart form (`file`, optional `language_code`, optional `mode`).
- `POST /api/v1/ai/understand`: JSON `{"text": "Har Monday meri GitHub repositories ke issues check karna"}` -> returns `CommandUnderstanding`.
- `POST /api/v1/ai/synthesize`: JSON `{"text": "Aapka command samajh aa gaya hai.", "language_code": "hi-IN"}` -> returns `audio/wav`.

## Privacy & Security

- Audio uploads are read in bounded 64 KB chunks in memory and are not written to permanent disk storage.
- Full audio, transcripts, prompts, and API keys are never logged.
- All Sarvam API calls occur server-side; credentials are never exposed to the frontend.

## Testing

Run the standard mocked test suite:

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

Run the optional live Sarvam smoke test (requires a real API key):

```powershell
cd backend
$env:RUN_LIVE_SARVAM_TESTS="1"
$env:SARVAM_API_KEY="your-real-sarvam-key"
.\.venv\Scripts\pytest.exe tests/live_sarvam_smoke.py -v
```
