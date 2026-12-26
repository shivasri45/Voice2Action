export interface WorkflowTrigger {
  type: 'manual' | 'schedule'
  cron?: string
  timezone?: string
}

export interface WorkflowNodeDef {
  id: string
  type: 'action' | 'condition'
  name?: string | null
  tool?: string
  params?: Record<string, unknown>
  condition?: {
    left: unknown
    operator: string
    right?: unknown
  }
}

export interface WorkflowEdgeDef {
  source: string
  target: string
  branch?: 'true' | 'false' | null
}

export interface WorkflowDefinition {
  schema_version: '1.0'
  version?: number
  name: string
  description?: string | null
  trigger: WorkflowTrigger
  nodes: WorkflowNodeDef[]
  edges: WorkflowEdgeDef[]
}

export interface ClarificationQuestion {
  id: string
  field: string
  question: string
  required: boolean
}

export interface ValidationIssue {
  code: string
  path: string
  message: string
}

export interface SchedulePreview {
  cron: string
  timezone: string
  summary: string
  next_runs: string[]
}

export interface CompileRequest {
  instruction: string
  language_code?: string
  timezone: string
  clarifications?: Record<string, string>
}

export type CompileResult =
  | {
      status: 'compiled'
      workflow: WorkflowDefinition
      summary: string
      warnings: string[]
      required_integrations: string[]
      required_permissions: string[]
      schedule_preview: SchedulePreview | null
      execution_ready: boolean
      topological_order: string[]
    }
  | {
      status: 'needs_clarification'
      questions: ClarificationQuestion[]
      partial_summary?: string | null
    }
  | {
      status: 'unsupported'
      reason: string
      unsupported_capabilities: string[]
    }
  | {
      status: 'invalid'
      reason: string
      errors: ValidationIssue[]
    }

export interface ValidateWorkflowResponse {
  valid: boolean
  execution_ready: boolean
  errors: ValidationIssue[]
  warnings: string[]
  required_integrations: string[]
  required_permissions: string[]
  topological_order: string[]
  schedule_preview: SchedulePreview | null
}
