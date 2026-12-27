import type {
  HealthResponse,
  PaginatedWorkflowList,
  ReadinessResponse,
  WorkflowSummary,
} from '../types/workflow'
import { apiRequest } from './client'

export function fetchHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>('/api/v1/health')
}

export function fetchReadiness(): Promise<ReadinessResponse> {
  return apiRequest<ReadinessResponse>('/api/v1/ready')
}

export function archiveWorkflow(workflowId: string): Promise<WorkflowSummary> {
  return apiRequest<WorkflowSummary>(`/api/v1/workflows/${workflowId}`, {
    method: 'DELETE',
  })
}

export function listWorkflows(params?: {
  limit?: number
  offset?: number
  includeArchived?: boolean
}): Promise<PaginatedWorkflowList> {
  const search = new URLSearchParams()
  if (params?.limit !== undefined) {
    search.set('limit', String(params.limit))
  }
  if (params?.offset !== undefined) {
    search.set('offset', String(params.offset))
  }
  if (params?.includeArchived) {
    search.set('include_archived', 'true')
  }
  const query = search.toString()
  return apiRequest<PaginatedWorkflowList>(
    `/api/v1/workflows${query ? `?${query}` : ''}`,
  )
}
