export type ScheduleStatus = 'active' | 'paused' | 'disabled'

export type OccurrenceStatus =
  | 'scheduled'
  | 'dispatched'
  | 'skipped'
  | 'missed'
  | 'blocked'
  | 'failed'

export interface WorkflowSchedule {
  id: string
  workflow_id: string
  workflow_version_id: string
  cron_expression: string
  timezone: string
  summary: string
  status: ScheduleStatus
  missed_policy: string
  overlap_policy: string
  last_scheduled_at: string | null
  next_run_at: string | null
  last_dispatch_outcome: string | null
  created_at: string
  updated_at: string
}

export interface ScheduleOccurrence {
  id: string
  schedule_id: string
  workflow_id: string
  workflow_version_id: string
  scheduled_for: string
  status: OccurrenceStatus
  run_id: string | null
  reason: string | null
  created_at: string
}

export interface ScheduleOccurrenceList {
  schedule_id: string
  items: ScheduleOccurrence[]
}

export interface SchedulePreviewOccurrence {
  utc: string
  local: string
}

export interface SchedulePreviewResponse {
  cron: string
  timezone: string
  summary: string
  occurrences: SchedulePreviewOccurrence[]
}

export interface SchedulerStatus {
  scheduler_enabled: boolean
  scheduler_running: boolean
  active_schedules: number
  registered_jobs: number
  pending_or_running_runs: number
  last_reconciled_at: string | null
  last_reconciliation_summary: {
    interrupted_runs: number
    missed_occurrences: number
    restored_schedules: number
  } | null
}
