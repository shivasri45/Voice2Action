import type {
  CompileRequest,
  CompileResult,
  ValidateWorkflowResponse,
  WorkflowDefinition,
} from '../types/compiler'
import type { WorkflowSummary } from '../types/workflow'
import { apiRequest } from './client'

export function compileWorkflow(payload: CompileRequest): Promise<CompileResult> {
  return apiRequest<CompileResult>('/api/v1/compiler/compile', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function validateWorkflow(
  definition: WorkflowDefinition,
): Promise<ValidateWorkflowResponse> {
  return apiRequest<ValidateWorkflowResponse>('/api/v1/compiler/validate', {
    method: 'POST',
    body: JSON.stringify({ definition }),
  })
}

export function saveWorkflowDraft(
  definition: WorkflowDefinition,
): Promise<WorkflowSummary> {
  return apiRequest<WorkflowSummary>('/api/v1/workflows', {
    method: 'POST',
    body: JSON.stringify({ definition }),
  })
}
