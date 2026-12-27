import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { synthesizeSpeech } from '../api/ai'
import {
  explainRunExecution,
  getReceiptDownloadUrl,
  getRunEvidence,
} from '../api/innovations'
import {
  approveWorkflowVersion,
  cancelWorkflowRun,
  createManualRun,
  getPreflight,
  getWorkflowDetail,
  getWorkflowRun,
  getWorkflowRunSteps,
  listWorkflowRuns,
} from '../api/runs'
import {
  activateWorkflow,
  getWorkflowSchedule,
  listScheduleOccurrences,
  pauseWorkflow,
  previewSchedule,
  resumeWorkflow,
} from '../api/schedules'
import type {
  ExecutionEvidenceReport,
  ExplanationLanguage,
  ExplanationResponse,
} from '../types/innovations'
import type {
  PreflightCheckResult,
  StepRun,
  StepRunStatus,
  WorkflowDetail,
  WorkflowRun,
  WorkflowRunStatus,
} from '../types/runs'
import type {
  ScheduleOccurrence,
  SchedulePreviewResponse,
  WorkflowSchedule,
} from '../types/schedules'
import { WorkflowGraphPreview } from './WorkflowGraphPreview'
import { WorkflowPatchPanel } from './WorkflowPatchPanel'
import { WorkflowSimulatorPanel } from './WorkflowSimulatorPanel'

type DetailTab = 'monitor' | 'patch' | 'simulate'

const TERMINAL_RUN_STATUSES = new Set<WorkflowRunStatus>([
  'succeeded',
  'failed',
  'cancelled',
  'indeterminate',
])

const RUN_BADGE_CLASSES: Record<WorkflowRunStatus, string> = {
  pending: 'bg-slate-100 text-slate-700',
  running: 'bg-blue-100 text-blue-800',
  succeeded: 'bg-emerald-100 text-emerald-800',
  failed: 'bg-rose-100 text-rose-800',
  cancelled: 'bg-slate-200 text-slate-700',
  indeterminate: 'bg-amber-100 text-amber-800',
  interrupted: 'bg-orange-100 text-orange-800',
}

const STEP_BADGE_CLASSES: Record<StepRunStatus, string> = {
  pending: 'bg-slate-100 text-slate-700',
  running: 'bg-blue-100 text-blue-800',
  succeeded: 'bg-emerald-100 text-emerald-800',
  failed: 'bg-rose-100 text-rose-800',
  skipped: 'bg-slate-100 text-slate-500',
  cancelled: 'bg-slate-200 text-slate-600',
  indeterminate: 'bg-amber-100 text-amber-800',
  interrupted: 'bg-orange-100 text-orange-800',
}

export function WorkflowExecutionMonitor({
  workflowId,
  onBack,
}: {
  workflowId: string
  onBack: () => void
}) {
  const [detail, setDetail] = useState<WorkflowDetail | null>(null)
  const [preflight, setPreflight] = useState<PreflightCheckResult | null>(null)
  const [runs, setRuns] = useState<WorkflowRun[]>([])
  const [selectedRun, setSelectedRun] = useState<WorkflowRun | null>(null)
  const [steps, setSteps] = useState<StepRun[]>([])
  const [ackExternal, setAckExternal] = useState(false)
  const [isLoading, setIsLoading] = useState(true)
  const [isSubmittingRun, setIsSubmittingRun] = useState(false)
  const [isApproving, setIsApproving] = useState(false)
  const [isCancelling, setIsCancelling] = useState(false)
  const [schedule, setSchedule] = useState<WorkflowSchedule | null>(null)
  const [schedulePreview, setSchedulePreview] =
    useState<SchedulePreviewResponse | null>(null)
  const [occurrences, setOccurrences] = useState<ScheduleOccurrence[]>([])
  const [isUpdatingSchedule, setIsUpdatingSchedule] = useState(false)
  const [detailTab, setDetailTab] = useState<DetailTab>('monitor')
  const [evidence, setEvidence] = useState<ExecutionEvidenceReport | null>(null)
  const [explainLang, setExplainLang] = useState<ExplanationLanguage>('hinglish')
  const [explanation, setExplanation] = useState<ExplanationResponse | null>(null)
  const [isExplaining, setIsExplaining] = useState(false)
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [isSynthesizing, setIsSynthesizing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const pollTimerRef = useRef<number | null>(null)

  const loadAll = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      const [wfDetail, pf, runList] = await Promise.all([
        getWorkflowDetail(workflowId),
        getPreflight(workflowId),
        listWorkflowRuns(workflowId, 15),
      ])
      setDetail(wfDetail)
      setPreflight(pf)
      setRuns(runList.items)

      if (wfDetail.current_definition?.trigger.type === 'schedule') {
        const cron = wfDetail.current_definition.trigger.cron ?? ''
        const tz = wfDetail.current_definition.trigger.timezone ?? 'UTC'
        if (cron) {
          void previewSchedule({ cron, timezone: tz, count: 5 })
            .then(setSchedulePreview)
            .catch(() => setSchedulePreview(null))
        }
        const sched = await getWorkflowSchedule(workflowId).catch(() => null)
        setSchedule(sched)
        if (sched) {
          const occs = await listScheduleOccurrences(sched.id, 15).catch(() => null)
          setOccurrences(occs?.items ?? [])
        } else {
          setOccurrences([])
        }
      } else {
        setSchedule(null)
        setSchedulePreview(null)
        setOccurrences([])
      }
      if (runList.items.length > 0) {
        const latest = runList.items[0]
        setSelectedRun(latest)
        const stepResp = await getWorkflowRunSteps(latest.id)
        setSteps(stepResp.items)
      } else {
        setSelectedRun(null)
        setSteps([])
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load workflow monitor.')
    } finally {
      setIsLoading(false)
    }
  }, [workflowId])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const refreshRun = useCallback(async (runId: string) => {
    try {
      const [runResp, stepResp, evResp] = await Promise.all([
        getWorkflowRun(runId),
        getWorkflowRunSteps(runId),
        getRunEvidence(runId).catch(() => null),
      ])
      setSelectedRun(runResp)
      setSteps(stepResp.items)
      setEvidence(evResp)
      setExplanation(null)
      setRuns((prev) =>
        prev.map((r) => (r.id === runResp.id ? runResp : r)),
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to refresh run status.')
    }
  }, [])

  const handleExplainRun = async () => {
    if (!selectedRun) return
    setIsExplaining(true)
    setError(null)
    try {
      const res = await explainRunExecution(selectedRun.id, explainLang)
      setExplanation(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate explanation.')
    } finally {
      setIsExplaining(false)
    }
  }

  const handleListenExplanation = async () => {
    if (!explanation) return
    setIsSynthesizing(true)
    try {
      const ttsLang = explainLang === 'en-IN' ? 'en-IN' : 'hi-IN'
      const blob = await synthesizeSpeech(
        explanation.explanation.slice(0, 1000),
        ttsLang,
      )
      if (audioUrl) URL.revokeObjectURL(audioUrl)
      setAudioUrl(URL.createObjectURL(blob))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Audio synthesis failed.')
    } finally {
      setIsSynthesizing(false)
    }
  }

  // Bounded polling: stops automatically on terminal status or unmount
  useEffect(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current)
      pollTimerRef.current = null
    }
    if (!selectedRun || TERMINAL_RUN_STATUSES.has(selectedRun.status)) {
      return
    }
    pollTimerRef.current = window.setInterval(() => {
      void refreshRun(selectedRun.id)
    }, 1000)

    return () => {
      if (pollTimerRef.current !== null) {
        window.clearInterval(pollTimerRef.current)
        pollTimerRef.current = null
      }
    }
  }, [selectedRun, refreshRun])

  const nodeStatuses = useMemo(() => {
    const map: Record<string, StepRunStatus> = {}
    for (const s of steps) {
      map[s.node_id] = s.status
    }
    return map
  }, [steps])

  const handleApprove = async () => {
    if (!detail?.current_version_id) return
    setIsApproving(true)
    setError(null)
    try {
      await approveWorkflowVersion(workflowId, {
        workflow_version_id: detail.current_version_id,
        acknowledge_external_side_effects: ackExternal,
      })
      const pf = await getPreflight(workflowId, detail.current_version_id)
      setPreflight(pf)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval failed.')
    } finally {
      setIsApproving(false)
    }
  }

  const handleStartRun = async () => {
    if (!detail?.current_version_id || isSubmittingRun) return
    setIsSubmittingRun(true)
    setError(null)
    try {
      const idempotencyKey =
        typeof crypto !== 'undefined' && 'randomUUID' in crypto
          ? crypto.randomUUID()
          : `run-${Date.now()}`
      const accepted = await createManualRun(workflowId, {
        workflow_version_id: detail.current_version_id,
        idempotency_key: idempotencyKey,
      })
      const [runResp, stepResp, runList] = await Promise.all([
        getWorkflowRun(accepted.run_id),
        getWorkflowRunSteps(accepted.run_id),
        listWorkflowRuns(workflowId, 15),
      ])
      setSelectedRun(runResp)
      setSteps(stepResp.items)
      setRuns(runList.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start workflow run.')
    } finally {
      setIsSubmittingRun(false)
    }
  }

  const handleCancelRun = async () => {
    if (!selectedRun) return
    setIsCancelling(true)
    setError(null)
    try {
      await cancelWorkflowRun(selectedRun.id)
      await refreshRun(selectedRun.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel run.')
    } finally {
      setIsCancelling(false)
    }
  }

  const handleScheduleAction = async (action: 'activate' | 'pause' | 'resume') => {
    setIsUpdatingSchedule(true)
    setError(null)
    try {
      const updated =
        action === 'activate'
          ? await activateWorkflow(workflowId)
          : action === 'pause'
            ? await pauseWorkflow(workflowId)
            : await resumeWorkflow(workflowId)
      setSchedule(updated)
      const [wfDetail, occs] = await Promise.all([
        getWorkflowDetail(workflowId),
        listScheduleOccurrences(updated.id, 15).catch(() => null),
      ])
      setDetail(wfDetail)
      setOccurrences(occs?.items ?? [])
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} schedule.`)
    } finally {
      setIsUpdatingSchedule(false)
    }
  }

  if (isLoading) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Loading workflow execution monitor...
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <button
            type="button"
            onClick={onBack}
            className="text-xs font-medium text-indigo-600 hover:underline"
          >
            ← Back to Workflows
          </button>
          <h1 className="mt-1 text-2xl font-semibold text-slate-900">
            {detail?.name ?? 'Workflow Monitor'}
          </h1>
          <p className="text-xs text-slate-500">
            Version v{detail?.current_version_number ?? '?'} • Immutable ID{' '}
            <code className="rounded bg-slate-100 px-1 py-0.5">
              {detail?.current_version_id ?? '—'}
            </code>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleStartRun()}
            disabled={!preflight?.ready || isSubmittingRun}
            className="rounded-md bg-indigo-600 px-4 py-2 text-xs font-medium text-white shadow-xs hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            {isSubmittingRun ? 'Starting Run...' : 'Run Workflow Manually'}
          </button>
          {selectedRun && !TERMINAL_RUN_STATUSES.has(selectedRun.status) && (
            <button
              type="button"
              onClick={() => void handleCancelRun()}
              disabled={isCancelling || selectedRun.cancellation_requested_at !== null}
              className="rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-50"
            >
              {selectedRun.cancellation_requested_at
                ? 'Cancellation Requested'
                : isCancelling
                  ? 'Cancelling...'
                  : 'Cancel Run'}
            </button>
          )}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"
        >
          {error}
        </div>
      )}

      <div className="flex gap-2 border-b border-slate-200 text-xs font-medium">
        <button
          type="button"
          onClick={() => setDetailTab('monitor')}
          className={`px-3 py-2 border-b-2 ${
            detailTab === 'monitor'
              ? 'border-indigo-600 text-indigo-600'
              : 'border-transparent text-slate-600 hover:text-slate-900'
          }`}
        >
          Execution &amp; Schedule Monitor
        </button>
        <button
          type="button"
          onClick={() => setDetailTab('patch')}
          className={`px-3 py-2 border-b-2 ${
            detailTab === 'patch'
              ? 'border-indigo-600 text-indigo-600'
              : 'border-transparent text-slate-600 hover:text-slate-900'
          }`}
        >
          Edit with AI (Patch) &amp; Versions
        </button>
        <button
          type="button"
          onClick={() => setDetailTab('simulate')}
          className={`px-3 py-2 border-b-2 ${
            detailTab === 'simulate'
              ? 'border-indigo-600 text-indigo-600'
              : 'border-transparent text-slate-600 hover:text-slate-900'
          }`}
        >
          Simulate &amp; What-If
        </button>
      </div>

      {detailTab === 'patch' && detail ? (
        <WorkflowPatchPanel detail={detail} onWorkflowUpdated={loadAll} />
      ) : detailTab === 'simulate' && detail ? (
        <WorkflowSimulatorPanel detail={detail} />
      ) : (
        <>

      {detail?.current_definition && (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Execution Graph
          </h2>
          <WorkflowGraphPreview
            workflow={detail.current_definition}
            nodeStatuses={selectedRun ? nodeStatuses : undefined}
          />
        </div>
      )}

      {preflight && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">
              Preflight &amp; Version Approval
            </h2>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                preflight.ready
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-amber-100 text-amber-800'
              }`}
            >
              {preflight.ready ? 'Ready to Run' : 'Action Required'}
            </span>
          </div>

          <div className="text-xs text-slate-600 space-y-1">
            <div>
              <strong>Tools:</strong>{' '}
              {preflight.required_tools.join(', ') || 'None'}
            </div>
            <div>
              <strong>Capabilities:</strong>{' '}
              {preflight.required_capabilities.join(', ') || 'None'}
            </div>
            {Object.keys(preflight.approved_destinations).length > 0 && (
              <div>
                <strong>Approved Destinations:</strong>{' '}
                {JSON.stringify(preflight.approved_destinations)}
              </div>
            )}
          </div>

          {preflight.errors.length > 0 && (
            <ul className="list-disc pl-5 text-xs text-rose-700 space-y-1">
              {preflight.errors.map((errMsg, idx) => (
                <li key={idx}>{errMsg}</li>
              ))}
            </ul>
          )}

          {preflight.warnings.length > 0 && (
            <ul className="list-disc pl-5 text-xs text-amber-700 space-y-1">
              {preflight.warnings.map((warnMsg, idx) => (
                <li key={idx}>{warnMsg}</li>
              ))}
            </ul>
          )}

          {!preflight.approved && (
            <div className="border-t border-slate-200 pt-3 flex flex-wrap items-center justify-between gap-3">
              {preflight.has_external_side_effects ? (
                <label className="flex items-center gap-2 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={ackExternal}
                    onChange={(e) => setAckExternal(e.target.checked)}
                  />
                  I acknowledge this version can perform external write side effects (cannot be undone).
                </label>
              ) : (
                <span className="text-xs text-slate-600">
                  Approve this exact immutable version before manual execution.
                </span>
              )}
              <button
                type="button"
                onClick={() => void handleApprove()}
                disabled={
                  isApproving ||
                  (preflight.has_external_side_effects && !ackExternal)
                }
                className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:bg-slate-300"
              >
                {isApproving ? 'Approving...' : 'Approve Version'}
              </button>
            </div>
          )}
        </div>
      )}

      {detail?.current_definition?.trigger.type === 'schedule' && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Automated Schedule
              </h2>
              <p className="text-xs text-slate-600">
                {schedule?.summary ??
                  schedulePreview?.summary ??
                  `Cron: ${detail.current_definition.trigger.cron}`}{' '}
                • Timezone: {detail.current_definition.trigger.timezone ?? 'UTC'}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium capitalize text-slate-700">
                {schedule?.status ?? 'not activated'}
              </span>
              {(!schedule || schedule.status === 'disabled') && (
                <button
                  type="button"
                  onClick={() => void handleScheduleAction('activate')}
                  disabled={!preflight?.ready || isUpdatingSchedule}
                  className="rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:bg-slate-300"
                >
                  Activate Schedule
                </button>
              )}
              {schedule?.status === 'active' && (
                <button
                  type="button"
                  onClick={() => void handleScheduleAction('pause')}
                  disabled={isUpdatingSchedule}
                  className="rounded-md border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-100"
                >
                  Pause
                </button>
              )}
              {schedule?.status === 'paused' && (
                <button
                  type="button"
                  onClick={() => void handleScheduleAction('resume')}
                  disabled={!preflight?.ready || isUpdatingSchedule}
                  className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:bg-slate-300"
                >
                  Resume
                </button>
              )}
            </div>
          </div>

          {schedule && (
            <div className="grid gap-2 text-xs text-slate-600 sm:grid-cols-3">
              <div>
                <strong>Next run:</strong>{' '}
                {schedule.next_run_at
                  ? new Date(schedule.next_run_at).toLocaleString()
                  : '—'}
              </div>
              <div>
                <strong>Last scheduled:</strong>{' '}
                {schedule.last_scheduled_at
                  ? new Date(schedule.last_scheduled_at).toLocaleString()
                  : '—'}
              </div>
              <div>
                <strong>Policies:</strong> {schedule.overlap_policy} /{' '}
                {schedule.missed_policy}
              </div>
            </div>
          )}

          {schedulePreview && schedulePreview.occurrences.length > 0 && (
            <div className="text-xs text-slate-600">
              <strong>Upcoming occurrences:</strong>
              <ul className="mt-1 grid gap-1 sm:grid-cols-2">
                {schedulePreview.occurrences.map((occ, idx) => (
                  <li key={idx} className="font-mono text-[11px] text-slate-500">
                    {occ.local}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {occurrences.length > 0 && (
            <div className="border-t border-slate-100 pt-2">
              <strong className="text-xs text-slate-700">
                Recent Scheduled Occurrences
              </strong>
              <ul className="mt-1 space-y-1 text-xs">
                {occurrences.map((occ) => (
                  <li
                    key={occ.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded bg-slate-50 px-2 py-1"
                  >
                    <span className="font-mono text-[11px] text-slate-600">
                      {new Date(occ.scheduled_for).toLocaleString()}
                    </span>
                    <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[11px] font-medium capitalize text-slate-700">
                      {occ.status}
                    </span>
                    {occ.reason && (
                      <span className="text-[11px] text-slate-500">{occ.reason}</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Run History ({runs.length})
          </h2>
          {runs.length === 0 ? (
            <p className="text-xs text-slate-500">No runs recorded yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {runs.map((run) => (
                <li key={run.id} className="py-2">
                  <button
                    type="button"
                    onClick={() => void refreshRun(run.id)}
                    className={`w-full rounded p-2 text-left text-xs transition ${
                      selectedRun?.id === run.id
                        ? 'bg-indigo-50 ring-1 ring-indigo-300'
                        : 'hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span
                        className={`rounded-full px-2 py-0.5 font-medium capitalize ${
                          RUN_BADGE_CLASSES[run.status]
                        }`}
                      >
                        {run.status}
                      </span>
                      <span className="text-slate-400">
                        {run.trigger_source} •{' '}
                        {new Date(run.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                    <div className="mt-1 font-mono text-[11px] text-slate-500 truncate">
                      {run.id}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="lg:col-span-2 rounded-lg border border-slate-200 bg-white p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">
              Step Execution Timeline
            </h2>
            {selectedRun && (
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${
                  RUN_BADGE_CLASSES[selectedRun.status]
                }`}
              >
                Run: {selectedRun.status}
              </span>
            )}
          </div>

          {selectedRun?.error_message && (
            <div className="mb-3 rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
              {selectedRun.error_message}
            </div>
          )}

          {steps.length === 0 ? (
            <p className="text-xs text-slate-500">
              Select or start a run to view step-by-step execution details.
            </p>
          ) : (
            <div className="space-y-3">
              {steps.map((step) => (
                <div
                  key={step.id}
                  className="rounded-md border border-slate-200 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-slate-900">
                      {step.node_id}{' '}
                      {step.tool_id && (
                        <span className="font-normal text-slate-500">
                          ({step.tool_id})
                        </span>
                      )}
                      <span className="ml-2 text-slate-400">
                        attempt #{step.attempt_number}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      {step.duration_ms !== null && (
                        <span className="text-slate-400">{step.duration_ms}ms</span>
                      )}
                      <span
                        className={`rounded-full px-2 py-0.5 font-medium capitalize ${
                          STEP_BADGE_CLASSES[step.status]
                        }`}
                      >
                        {step.status}
                      </span>
                    </div>
                  </div>
                  {step.error_message && (
                    <div className="mt-2 text-rose-700">
                      Error ({step.error_category ?? 'error'}): {step.error_message}
                    </div>
                  )}
                  {step.output_metadata && (
                    <pre className="mt-2 max-h-40 overflow-auto rounded bg-slate-50 p-2 text-[11px] text-slate-700">
                      {JSON.stringify(step.output_metadata, null, 2)}
                    </pre>
                  )}
                </div>
              ))}
            </div>
          )}

          {selectedRun && (
            <div className="mt-5 border-t border-slate-200 pt-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-semibold text-slate-900">
                  Execution Evidence &amp; Multilingual Explanation
                </h3>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <a
                    href={getReceiptDownloadUrl(selectedRun.id, 'json')}
                    download
                    className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Download JSON Receipt
                  </a>
                  <a
                    href={getReceiptDownloadUrl(selectedRun.id, 'markdown')}
                    download
                    className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Markdown Receipt
                  </a>
                </div>
              </div>

              {evidence && (
                <div className="rounded bg-slate-50 p-3 text-xs text-slate-700 space-y-1">
                  <div>
                    <strong>Version:</strong> v{evidence.workflow_version_number} •{' '}
                    <strong>Provider Confirmations:</strong>{' '}
                    {evidence.provider_confirmations.length}
                  </div>
                  {evidence.notes.map((n, i) => (
                    <div key={i} className="text-[11px] text-slate-500">
                      • {n}
                    </div>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={explainLang}
                  onChange={(e) =>
                    setExplainLang(e.target.value as ExplanationLanguage)
                  }
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                >
                  <option value="hinglish">Hinglish</option>
                  <option value="hi-IN">Hindi (hi-IN)</option>
                  <option value="en-IN">English (en-IN)</option>
                </select>
                <button
                  type="button"
                  onClick={() => void handleExplainRun()}
                  disabled={isExplaining}
                  className="rounded bg-indigo-600 px-3 py-1 text-xs font-medium text-white hover:bg-indigo-700 disabled:bg-slate-300"
                >
                  {isExplaining ? 'Explaining...' : 'Explain with Sarvam'}
                </button>
                {explanation && (
                  <button
                    type="button"
                    onClick={() => void handleListenExplanation()}
                    disabled={isSynthesizing}
                    className="rounded border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    {isSynthesizing ? 'Synthesizing...' : 'Listen (Bulbul)'}
                  </button>
                )}
              </div>

              {explanation && (
                <div className="rounded border border-indigo-200 bg-indigo-50 p-3 text-xs text-indigo-950 space-y-2">
                  <div>{explanation.explanation}</div>
                  <div className="text-[11px] text-indigo-700">
                    Source: {explanation.source}
                  </div>
                  {audioUrl && <audio controls src={audioUrl} className="w-full" />}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
        </>
      )}
    </div>
  )
}
