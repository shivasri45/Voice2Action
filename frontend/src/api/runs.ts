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
