import type {
  CancelRunResponse,
  PaginatedWorkflowRunList,
  PreflightCheckResult,
  StepRunList,
  WorkflowDetail,
  WorkflowRun,
  WorkflowRunAccepted,
  WorkflowVersionApproval,
} from '../types/runs'
import { apiRequest } from './client'

export function getWorkflowDetail(workflowId: string): Promise<WorkflowDetail> {
  return apiRequest<WorkflowDetail>(`/api/v1/workflows/${workflowId}`)
}

export function getPreflight(
  workflowId: string,
  versionId?: string,
): Promise<PreflightCheckResult> {
  const query = versionId ? `?workflow_version_id=${encodeURIComponent(versionId)}` : ''
  return apiRequest<PreflightCheckResult>(
    `/api/v1/workflows/${workflowId}/preflight${query}`,
  )
}

export function approveWorkflowVersion(
  workflowId: string,
  payload: {
    workflow_version_id?: string
    acknowledge_external_side_effects: boolean
  },
): Promise<WorkflowVersionApproval> {
  return apiRequest<WorkflowVersionApproval>(
    `/api/v1/workflows/${workflowId}/approve`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function createManualRun(
  workflowId: string,
  payload: {
    workflow_version_id?: string
    idempotency_key?: string
  },
): Promise<WorkflowRunAccepted> {
  return apiRequest<WorkflowRunAccepted>(`/api/v1/workflows/${workflowId}/runs`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function listWorkflowRuns(
  workflowId: string,
  limit = 10,
): Promise<PaginatedWorkflowRunList> {
  return apiRequest<PaginatedWorkflowRunList>(
    `/api/v1/workflows/${workflowId}/runs?limit=${limit}&offset=0`,
  )
}

export function listAllRuns(params?: {
  workflowId?: string
  status?: string
  triggerSource?: string
  limit?: number
  offset?: number
}): Promise<PaginatedWorkflowRunList> {
  const search = new URLSearchParams()
  if (params?.workflowId) search.set('workflow_id', params.workflowId)
  if (params?.status) search.set('status', params.status)
  if (params?.triggerSource) search.set('trigger_source', params.triggerSource)
  if (params?.limit !== undefined) search.set('limit', String(params.limit))
  if (params?.offset !== undefined) search.set('offset', String(params.offset))
  const qs = search.toString()
  return apiRequest<PaginatedWorkflowRunList>(
    `/api/v1/runs${qs ? `?${qs}` : ''}`,
  )
}

export function getWorkflowRun(runId: string): Promise<WorkflowRun> {
  return apiRequest<WorkflowRun>(`/api/v1/runs/${runId}`)
}

export function getWorkflowRunSteps(runId: string): Promise<StepRunList> {
  return apiRequest<StepRunList>(`/api/v1/runs/${runId}/steps`)
}

export function cancelWorkflowRun(runId: string): Promise<CancelRunResponse> {
  return apiRequest<CancelRunResponse>(`/api/v1/runs/${runId}/cancel`, {
    method: 'POST',
  })
}
