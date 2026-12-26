export type ToolStatus =
  | 'planned'
  | 'implemented_unconfigured'
  | 'configured_unverified'
  | 'available'
  | 'unavailable'

export interface IntegrationStatusItem {
  id: 'github' | 'telegram' | 'sarvam' | 'utility'
  display_name: string
  description: string
  status: ToolStatus
  configured: boolean
  verified: boolean | null
  last_verified_at: string | null
  last_error: string | null
  tools: string[]
  setup_hint: string
}

export interface ToolResult {
  invocation_id: string
  tool_id: string
  status: 'succeeded' | 'failed' | 'indeterminate'
  output: Record<string, unknown> | null
  metadata: {
    duration_ms: number
    provider: string
    attempt: number
    provider_request_id: string | null
  }
  error: {
    code: string
    message: string
  } | null
}

export interface ToolConfirmResponse {
  confirmation_token: string
  expires_in_seconds: number
  destination: string
  tool_id: string
}
