import type {
  ExecutionEvidenceReport,
  ExplanationLanguage,
  ExplanationResponse,
  PaginatedVersionList,
  PatchPreviewResponse,
  ScenarioCompareResponse,
  SimulationReport,
} from '../types/innovations'
import type { WorkflowDetail } from '../types/runs'
import { API_BASE_URL, apiRequest } from './client'

export function previewWorkflowPatch(
  workflowId: string,
  payload: {
    instruction: string
    base_version_id?: string
    clarifications?: Record<string, string>
  },
): Promise<PatchPreviewResponse> {
  return apiRequest<PatchPreviewResponse>(
    `/api/v1/workflows/${workflowId}/patch/preview`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function commitWorkflowPatch(
  workflowId: string,
  proposalId: string,
): Promise<WorkflowDetail> {
  return apiRequest<WorkflowDetail>(
    `/api/v1/workflows/${workflowId}/patch/commit`,
    {
      method: 'POST',
      body: JSON.stringify({ proposal_id: proposalId }),
    },
  )
}

export function listWorkflowVersions(
  workflowId: string,
  limit = 20,
): Promise<PaginatedVersionList> {
  return apiRequest<PaginatedVersionList>(
    `/api/v1/workflows/${workflowId}/versions?limit=${limit}&offset=0`,
  )
}

export function restoreWorkflowVersion(
  workflowId: string,
  versionId: string,
): Promise<WorkflowDetail> {
  return apiRequest<WorkflowDetail>(
    `/api/v1/workflows/${workflowId}/versions/${versionId}/restore`,
    {
      method: 'POST',
    },
  )
}

export function simulateWorkflow(
  workflowId: string,
  payload: {
    workflow_version_id?: string
    scenario_name?: string
    node_outputs?: Record<string, Record<string, unknown>>
  },
): Promise<SimulationReport> {
  return apiRequest<SimulationReport>(`/api/v1/workflows/${workflowId}/simulate`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function compareWorkflowScenarios(
  workflowId: string,
  payload: {
    workflow_version_id?: string
    scenarios: Array<{
      name: string
      node_outputs: Record<string, Record<string, unknown>>
    }>
  },
): Promise<ScenarioCompareResponse> {
  return apiRequest<ScenarioCompareResponse>(
    `/api/v1/workflows/${workflowId}/scenarios/compare`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function getRunEvidence(runId: string): Promise<ExecutionEvidenceReport> {
  return apiRequest<ExecutionEvidenceReport>(`/api/v1/runs/${runId}/evidence`)
}

export function getReceiptDownloadUrl(
  runId: string,
  format: 'json' | 'markdown' = 'json',
): string {
  return `${API_BASE_URL}/api/v1/runs/${runId}/receipt?format=${format}`
}

export function explainRunExecution(
  runId: string,
  language: ExplanationLanguage = 'hinglish',
): Promise<ExplanationResponse> {
  return apiRequest<ExplanationResponse>(`/api/v1/runs/${runId}/explain`, {
    method: 'POST',
    body: JSON.stringify({ language }),
  })
}
