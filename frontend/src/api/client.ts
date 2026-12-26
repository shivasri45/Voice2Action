import type { ApiErrorEnvelope } from '../types/workflow'

const rawBaseUrl = import.meta.env.VITE_API_BASE_URL as string | undefined
export const API_BASE_URL = (rawBaseUrl?.trim() || 'http://127.0.0.1:8000').replace(/\/+$/, '')

export class ApiClientError extends Error {
  readonly status: number
  readonly code: string

  constructor(message: string, status: number, code = 'api_error') {
    super(message)
    this.name = 'ApiClientError'
    this.status = status
    this.code = code
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path}`
  const response = await fetch(url, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  })

  if (!response.ok) {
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
    throw new ApiClientError(message, response.status, code)
  }

  return (await response.json()) as T
}
