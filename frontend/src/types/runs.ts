import type { WorkflowDefinition } from './compiler'
import type { WorkflowSummary } from './workflow'

export type WorkflowRunStatus =
  | 'pending'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'cancelled'
  | 'indeterminate'
  | 'interrupted'

export type StepRunStatus =
  | 'pending'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'skipped'
  | 'cancelled'
  | 'indeterminate'
  | 'interrupted'

export interface WorkflowDetail extends WorkflowSummary {
  current_definition: WorkflowDefinition | null
}

export interface PreflightCheckResult {
  ready: boolean
  workflow_id: string
  workflow_version_id: string
  approved: boolean
  approval_id: string | null
  required_tools: string[]
  required_capabilities: string[]
  approved_destinations: Record<string, string>
  has_external_side_effects: boolean
  errors: string[]
  warnings: string[]
}

export interface WorkflowVersionApproval {
  id: string
  workflow_id: string
  workflow_version_id: string
  approved_tools: string[]
  approved_capabilities: string[]
  approved_destinations: Record<string, string>
  side_effect_boundaries: Record<string, unknown>
  approved_at: string
  revoked_at: string | null
}

export interface WorkflowRunAccepted {
  run_id: string
  workflow_id: string
  workflow_version_id: string
  status: WorkflowRunStatus
}

export interface WorkflowRun {
  id: string
  workflow_id: string
  workflow_version_id: string
  approval_id: string | null
  status: WorkflowRunStatus
  trigger_source: string
  scheduled_for: string | null
  started_at: string | null
  completed_at: string | null
  cancellation_requested_at: string | null
  error_message: string | null
  execution_metadata: Record<string, unknown> | null
  created_at: string
}

export interface PaginatedWorkflowRunList {
  items: WorkflowRun[]
  total: number
  limit: number
  offset: number
}

export interface StepRun {
  id: string
  workflow_run_id: string
  node_id: string
  tool_id: string | null
  status: StepRunStatus
  attempt_number: number
  started_at: string | null
  completed_at: string | null
  duration_ms: number | null
  input_metadata: Record<string, unknown> | null
  output_metadata: Record<string, unknown> | null
  error_category: string | null
  error_message: string | null
  provider_request_id: string | null
  created_at: string
}

export interface StepRunList {
  run_id: string
  items: StepRun[]
}

export interface CancelRunResponse {
  run_id: string
  status: WorkflowRunStatus
  cancellation_requested: boolean
  cancellation_requested_at: string | null
  message: string
}
