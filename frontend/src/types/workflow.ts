export interface HealthResponse {
  status: 'ok'
  service: string
  environment: string
}

export interface ReadinessResponse {
  status: 'ready' | 'unavailable'
  database: 'connected' | 'disconnected'
}

export type WorkflowStatus = 'draft' | 'active' | 'paused' | 'archived'

export interface WorkflowSummary {
  id: string
  name: string
  description: string | null
  status: WorkflowStatus
  current_version_id: string | null
  current_version_number: number | null
  created_at: string
  updated_at: string
}

export interface PaginatedWorkflowList {
  items: WorkflowSummary[]
  total: number
  limit: number
  offset: number
}

export interface ApiErrorEnvelope {
  error: {
    code: string
    message: string
    details?: unknown
    correlation_id?: string | null
  }
}
