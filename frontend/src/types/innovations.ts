import type { ClarificationQuestion, ValidationIssue, WorkflowDefinition } from './compiler'
import type { StepRunStatus, WorkflowRunStatus } from './runs'

export type NodeDiffStatus = 'unchanged' | 'added' | 'removed' | 'modified'

export interface SemanticChangeItem {
  category: string
  node_id: string | null
  field: string | null
  before: unknown
  after: unknown
  summary: string
}

export interface WorkflowSemanticDiff {
  changes: SemanticChangeItem[]
  node_diff_status: Record<string, NodeDiffStatus>
  requires_new_approval: boolean
  schedule_affected: boolean
  permissions_changed: boolean
  added_permissions: string[]
  removed_permissions: string[]
}

export interface PatchPreviewResponse {
  status: 'ready' | 'needs_clarification' | 'unsupported' | 'invalid'
  proposal_id: string | null
  base_version_id: string
  base_version_number: number
  summary: string
  patch: {
    base_version: number
    operations: Array<Record<string, unknown>>
  } | null
  proposed_definition: WorkflowDefinition | null
  diff: WorkflowSemanticDiff | null
  validation_errors: ValidationIssue[]
  questions: ClarificationQuestion[]
  warnings: string[]
  reason: string | null
}

export interface WorkflowVersionItem {
  id: string
  workflow_id: string
  version_number: number
  definition: WorkflowDefinition
  created_at: string
}

export interface PaginatedVersionList {
  items: WorkflowVersionItem[]
  total: number
  limit: number
  offset: number
}

export interface SimulationNodeTrace {
  node_id: string
  node_type: 'action' | 'condition'
  tool_id: string | null
  simulation_status: 'would_execute' | 'would_skip' | 'blocked' | 'unknown'
  condition_result: boolean | null
  resolved_params: Record<string, unknown> | null
  simulated_output: Record<string, unknown> | null
  proposed_external_action: Record<string, unknown> | null
  error: string | null
}

export interface SimulationReport {
  mode: 'offline_simulation'
  banner: string
  workflow_id: string
  workflow_version_id: string
  scenario_name: string
  overall_outcome: 'would_succeed' | 'would_fail' | 'blocked'
  executed_nodes: string[]
  skipped_nodes: string[]
  proposed_external_actions: Array<Record<string, unknown>>
  required_permissions: string[]
  warnings: string[]
  trace: SimulationNodeTrace[]
}

export interface ScenarioCompareResponse {
  mode: 'offline_simulation'
  banner: string
  workflow_id: string
  workflow_version_id: string
  results: SimulationReport[]
}

export type EvidenceClassification =
  | 'application_observed'
  | 'provider_confirmed'
  | 'derived_condition_result'
  | 'indeterminate'

export interface NodeEvidenceEntry {
  node_id: string
  tool_id: string | null
  attempt_number: number
  status: StepRunStatus
  evidence_type: EvidenceClassification
  started_at: string | null
  completed_at: string | null
  duration_ms: number | null
  provider_request_id: string | null
  confirmed_by_provider: boolean | null
  summary: string
  sanitized_output: Record<string, unknown> | null
  error_category: string | null
  error_message: string | null
}

export interface ExecutionEvidenceReport {
  run_id: string
  workflow_id: string
  workflow_version_id: string
  workflow_version_number: number
  workflow_name: string
  trigger_source: string
  scheduled_for: string | null
  status: WorkflowRunStatus
  is_complete: boolean
  started_at: string | null
  completed_at: string | null
  error_message: string | null
  executed_nodes: string[]
  skipped_nodes: string[]
  indeterminate_nodes: string[]
  condition_decisions: Record<string, boolean>
  provider_confirmations: Array<Record<string, unknown>>
  node_evidence: NodeEvidenceEntry[]
  notes: string[]
}

export type ExplanationLanguage = 'en-IN' | 'hi-IN' | 'hinglish'

export interface ExplanationResponse {
  language: ExplanationLanguage
  explanation: string
  source: 'sarvam_llm' | 'deterministic_fallback'
  provider_request_id: string | null
  warnings: string[]
}
