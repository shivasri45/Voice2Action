import type {
  CommandUnderstanding,
  TranscribeResponse,
  TranscriptionMode,
} from '../types/ai'
import type { ApiErrorEnvelope } from '../types/workflow'
import { API_BASE_URL, ApiClientError, apiRequest } from './client'

async function parseErrorResponse(response: Response): Promise<ApiClientError> {
  let message = `Request failed with status ${response.status}`
  let code = 'http_error'
  try {
    const parsed = (await response.json()) as Partial<ApiErrorEnvelope>
    if (parsed.error?.message) {
      message = parsed.error.message
    }
    if (parsed.error?.code) {
      code = parsed.error.code
    }
  } catch {
    // Ignore non-JSON error bodies
  }
  return new ApiClientError(message, response.status, code)
}

export async function transcribeAudio(
  audioBlob: Blob,
  filename: string,
  options?: { languageCode?: string; mode?: TranscriptionMode },
): Promise<TranscribeResponse> {
  const formData = new FormData()
  formData.append('file', audioBlob, filename)
  if (options?.languageCode) {
    formData.append('language_code', options.languageCode)
  }
  if (options?.mode) {
    formData.append('mode', options.mode)
  }

  const response = await fetch(`${API_BASE_URL}/api/v1/ai/transcribe`, {
    method: 'POST',
    body: formData,
  })
  if (!response.ok) {
    throw await parseErrorResponse(response)
  }
  return (await response.json()) as TranscribeResponse
}

export function understandCommand(text: string): Promise<CommandUnderstanding> {
  return apiRequest<CommandUnderstanding>('/api/v1/ai/understand', {
    method: 'POST',
    body: JSON.stringify({ text }),
  })
}

export async function synthesizeSpeech(
  text: string,
  languageCode: string,
): Promise<Blob> {
  const response = await fetch(`${API_BASE_URL}/api/v1/ai/synthesize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, language_code: languageCode }),
  })
  if (!response.ok) {
    throw await parseErrorResponse(response)
  }
  return response.blob()
}
