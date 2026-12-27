import type {
  ScheduleOccurrenceList,
  SchedulePreviewResponse,
  SchedulerStatus,
  WorkflowSchedule,
} from '../types/schedules'
import { apiRequest } from './client'

export function getWorkflowSchedule(workflowId: string): Promise<WorkflowSchedule> {
  return apiRequest<WorkflowSchedule>(`/api/v1/workflows/${workflowId}/schedule`)
}

export function activateWorkflow(workflowId: string): Promise<WorkflowSchedule> {
  return apiRequest<WorkflowSchedule>(`/api/v1/workflows/${workflowId}/activate`, {
    method: 'POST',
  })
}

export function pauseWorkflow(workflowId: string): Promise<WorkflowSchedule> {
  return apiRequest<WorkflowSchedule>(`/api/v1/workflows/${workflowId}/pause`, {
    method: 'POST',
  })
}

export function resumeWorkflow(workflowId: string): Promise<WorkflowSchedule> {
  return apiRequest<WorkflowSchedule>(`/api/v1/workflows/${workflowId}/resume`, {
    method: 'POST',
  })
}

export function previewSchedule(payload: {
  cron: string
  timezone: string
  count?: number
}): Promise<SchedulePreviewResponse> {
  return apiRequest<SchedulePreviewResponse>('/api/v1/schedules/preview', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function listScheduleOccurrences(
  scheduleId: string,
  limit = 20,
): Promise<ScheduleOccurrenceList> {
  return apiRequest<ScheduleOccurrenceList>(
    `/api/v1/schedules/${scheduleId}/occurrences?limit=${limit}`,
  )
}

export function getSchedulerStatus(): Promise<SchedulerStatus> {
  return apiRequest<SchedulerStatus>('/api/v1/scheduler/status')
}

export function listAllSchedules(): Promise<{
  items: WorkflowSchedule[]
  total: number
}> {
  return apiRequest<{ items: WorkflowSchedule[]; total: number }>(
    '/api/v1/schedules',
  )
}
