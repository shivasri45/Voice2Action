import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  Mic,
  Sparkles,
  Square,
  Workflow as WorkflowIcon,
  XCircle,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { transcribeAudio } from '../../api/ai'
import { listAllRuns } from '../../api/runs'
import { listAllSchedules } from '../../api/schedules'
import { listWorkflows } from '../../api/workflows'
import { usePreferences } from '../../app/providers'
import {
  Card,
  EmptyState,
  ErrorBanner,
  SkeletonCard,
  StatusBadge,
} from '../../components/ui/Primitives'

const EXAMPLE_COMMANDS = [
  'Har Monday subah 10 baje octocat/hello-world ke open issues check karo aur agar 5 se zyada hain toh Telegram par alert bhejo.',
  'Roz shaam 6 baje octocat ke repositories list karo.',
  'Get current time in Asia/Kolkata and create a daily status report.',
]

export function DashboardPage() {
  const navigate = useNavigate()
  const { preferences } = usePreferences()
  const [commandText, setCommandText] = useState('')
  const [isRecording, setIsRecording] = useState(false)
  const [isTranscribing, setIsTranscribing] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [audioLevel, setAudioLevel] = useState(0)
  const [micError, setMicError] = useState<string | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const timerRef = useRef<number | null>(null)
  const rafRef = useRef<number | null>(null)

  useEffect(() => {
    return () => {
      if (timerRef.current) window.clearInterval(timerRef.current)
      if (rafRef.current) cancelAnimationFrame(rafRef.current)
      streamRef.current?.getTracks().forEach((t) => t.stop())
    }
  }, [])

  const workflowsQuery = useQuery({
    queryKey: ['dashboard-workflows'],
    queryFn: () => listWorkflows({ limit: 50, offset: 0 }),
  })
  const schedulesQuery = useQuery({
    queryKey: ['dashboard-schedules'],
    queryFn: listAllSchedules,
  })
  const recentRunsQuery = useQuery({
    queryKey: ['dashboard-recent-runs'],
    queryFn: () => listAllRuns({ limit: 8, offset: 0 }),
  })
  const succeededCountQuery = useQuery({
    queryKey: ['dashboard-succeeded-count'],
    queryFn: () => listAllRuns({ status: 'succeeded', limit: 1, offset: 0 }),
  })
  const failedCountQuery = useQuery({
    queryKey: ['dashboard-failed-count'],
    queryFn: () => listAllRuns({ status: 'failed', limit: 1, offset: 0 }),
  })

  const startRecording = async () => {
    setMicError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      const recorder = new MediaRecorder(stream)
      recorderRef.current = recorder
      const chunks: BlobPart[] = []

      // Real audio level metering when Web Audio API is available
      try {
        const audioCtx = new AudioContext()
        const source = audioCtx.createMediaStreamSource(stream)
        const analyser = audioCtx.createAnalyser()
        analyser.fftSize = 64
        source.connect(analyser)
        const data = new Uint8Array(analyser.frequencyBinCount)
        const tick = () => {
          analyser.getByteFrequencyData(data)
          const avg = data.reduce((a, b) => a + b, 0) / (data.length || 1)
          setAudioLevel(Math.min(100, Math.round((avg / 128) * 100)))
          rafRef.current = requestAnimationFrame(tick)
        }
        tick()
      } catch {
        setAudioLevel(25)
      }

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data)
      }
      recorder.onstop = async () => {
        if (timerRef.current) window.clearInterval(timerRef.current)
        if (rafRef.current) cancelAnimationFrame(rafRef.current)
        stream.getTracks().forEach((t) => t.stop())
        setAudioLevel(0)
        setIsTranscribing(true)
        try {
          const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
          const res = await transcribeAudio(blob, 'dashboard-command.webm', {
            mode: 'codemix',
          })
          setCommandText(res.transcript)
        } catch (err) {
          setMicError(
            err instanceof Error ? err.message : 'Transcription failed.',
          )
        } finally {
          setIsTranscribing(false)
        }
      }

      setSeconds(0)
      timerRef.current = window.setInterval(() => {
        setSeconds((s) => s + 1)
      }, 1000)
      recorder.start()
      setIsRecording(true)
    } catch (err) {
      setMicError(
        err instanceof Error
          ? err.message
          : 'Microphone permission denied or unavailable.',
      )
    }
  }

  const stopRecording = () => {
    recorderRef.current?.stop()
    setIsRecording(false)
  }

  const handleCompileRedirect = () => {
    const trimmed = commandText.trim()
    if (!trimmed) return
    navigate(`/create?instruction=${encodeURIComponent(trimmed)}`)
  }

  const workflows = workflowsQuery.data?.items ?? []
  const schedules = schedulesQuery.data?.items ?? []
  const activeSchedules = schedules.filter((s) => s.status === 'active')
  const recentRuns = recentRunsQuery.data?.items ?? []
  const workflowNameById = new Map(workflows.map((w) => [w.id, w.name]))

  return (
    <div className="space-y-6">
      {/* Metrics Row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--v2a-muted)]">
            <span>Total Workflows</span>
            <WorkflowIcon className="h-4 w-4 text-indigo-400" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-semibold">
            {workflowsQuery.data?.total ?? '—'}
          </div>
          <div className="mt-1 text-[11px] text-[var(--v2a-muted)]">
            {activeSchedules.length} active scheduled
          </div>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--v2a-muted)]">
            <span>Completed Runs</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-semibold text-emerald-400">
            {succeededCountQuery.data?.total ?? '—'}
          </div>
          <div className="mt-1 text-[11px] text-[var(--v2a-muted)]">
            Persisted succeeded runs
          </div>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--v2a-muted)]">
            <span>Failed Runs</span>
            <XCircle className="h-4 w-4 text-rose-400" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-semibold text-rose-400">
            {failedCountQuery.data?.total ?? '—'}
          </div>
          <div className="mt-1 text-[11px] text-[var(--v2a-muted)]">
            Requires review
          </div>
        </Card>

        <Card className="p-4">
          <div className="flex items-center justify-between text-xs text-[var(--v2a-muted)]">
            <span>Upcoming Schedules</span>
            <CalendarClock className="h-4 w-4 text-sky-400" aria-hidden="true" />
          </div>
          <div className="mt-2 text-2xl font-semibold text-sky-400">
            {activeSchedules.length}
          </div>
          <div className="mt-1 text-[11px] text-[var(--v2a-muted)]">
            {activeSchedules[0]?.next_run_at
              ? `Next: ${new Date(activeSchedules[0].next_run_at).toLocaleString()}`
              : 'No active schedules'}
          </div>
        </Card>
      </div>

      {/* Primary Voice Command Panel */}
      <Card className="p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-indigo-400" aria-hidden="true" />
              <h2 className="text-base font-semibold">Voice Command Studio</h2>
            </div>
            <p className="mt-1 text-xs text-[var(--v2a-muted)]">
              Speak or type in Hindi, English, or Hinglish ({preferences.preferredLanguage}).
              Audio is transcribed via Sarvam Saaras.
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() => (isRecording ? stopRecording() : void startRecording())}
              disabled={isTranscribing}
              className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 font-medium text-white transition ${
                isRecording
                  ? 'bg-rose-600 hover:bg-rose-700'
                  : 'bg-indigo-600 hover:bg-indigo-700'
              } disabled:opacity-50`}
            >
              {isRecording ? (
                <>
                  <Square className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Stop ({seconds}s)</span>
                </>
              ) : (
                <>
                  <Mic className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{isTranscribing ? 'Transcribing...' : 'Record Voice'}</span>
                </>
              )}
            </button>
          </div>
        </div>

        {isRecording && (
          <div className="mt-3 flex items-center gap-3 rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-3 py-2 text-xs">
            <span className="h-2 w-2 rounded-full bg-rose-500" aria-hidden="true" />
            <span>Listening...</span>
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-[var(--v2a-elevated)]">
              <div
                className="h-full bg-indigo-400 transition-all"
                style={{ width: `${Math.max(8, audioLevel)}%` }}
              />
            </div>
            <span className="font-mono text-[11px]">{seconds}s / 30s</span>
          </div>
        )}

        {micError && (
          <div className="mt-3">
            <ErrorBanner title="Voice capture issue" message={micError} />
          </div>
        )}

        <div className="mt-4 flex flex-col gap-3 sm:flex-row">
          <textarea
            rows={2}
            value={commandText}
            onChange={(e) => setCommandText(e.target.value)}
            placeholder="e.g. Har Monday subah 10 baje GitHub issues check karo..."
            aria-label="Workflow voice or text command"
            className="flex-1 rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] p-3 text-sm text-[var(--v2a-text)] placeholder:text-[var(--v2a-muted)] focus:border-indigo-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={handleCompileRedirect}
            disabled={!commandText.trim()}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <span>Compile Workflow</span>
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-medium text-[var(--v2a-muted)]">
            Examples:
          </span>
          {EXAMPLE_COMMANDS.map((ex, i) => (
            <button
              key={i}
              type="button"
              onClick={() => setCommandText(ex)}
              className="rounded-full border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-1 text-left text-[11px] text-[var(--v2a-muted)] hover:border-indigo-500/40 hover:text-[var(--v2a-text)]"
            >
              {ex.length > 68 ? `${ex.slice(0, 68)}...` : ex}
            </button>
          ))}
        </div>
      </Card>

      {/* Active Workflows & Recent Activity */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Workflows</h2>
            <Link
              to="/workflows"
              className="text-xs font-medium text-indigo-400 hover:underline"
            >
              View all
            </Link>
          </div>
          {workflowsQuery.isLoading ? (
            <SkeletonCard />
          ) : workflowsQuery.isError ? (
            <ErrorBanner
              message="Could not load workflows."
              onRetry={() => void workflowsQuery.refetch()}
            />
          ) : workflows.length === 0 ? (
            <EmptyState
              icon={<WorkflowIcon className="h-8 w-8" />}
              title="No workflows yet"
              description="Create your first voice-driven automation above."
            />
          ) : (
            <ul className="divide-y divide-[var(--v2a-border)]">
              {workflows.slice(0, 5).map((wf) => (
                <li
                  key={wf.id}
                  className="flex items-center justify-between gap-3 py-3 text-xs"
                >
                  <div className="min-w-0">
                    <Link
                      to={`/workflows/${wf.id}`}
                      className="font-medium text-[var(--v2a-text)] hover:text-indigo-400 hover:underline truncate block"
                    >
                      {wf.name}
                    </Link>
                    <div className="text-[11px] text-[var(--v2a-muted)]">
                      v{wf.current_version_number ?? 1} • Updated{' '}
                      {new Date(wf.updated_at).toLocaleDateString()}
                    </div>
                  </div>
                  <StatusBadge status={wf.status} />
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent Executions</h2>
            <Link
              to="/history"
              className="text-xs font-medium text-indigo-400 hover:underline"
            >
              Execution History
            </Link>
          </div>
          {recentRunsQuery.isLoading ? (
            <SkeletonCard />
          ) : recentRunsQuery.isError ? (
            <ErrorBanner
              message="Could not load recent executions."
              onRetry={() => void recentRunsQuery.refetch()}
            />
          ) : recentRuns.length === 0 ? (
            <EmptyState
              icon={<Activity className="h-8 w-8" />}
              title="No executions yet"
              description="Approve and run a workflow to inspect live evidence and timelines."
            />
          ) : (
            <ul className="divide-y divide-[var(--v2a-border)]">
              {recentRuns.slice(0, 5).map((run) => (
                <li
                  key={run.id}
                  className="flex items-center justify-between gap-3 py-3 text-xs"
                >
                  <div className="min-w-0">
                    <Link
                      to={`/workflows/${run.workflow_id}`}
                      className="font-medium text-[var(--v2a-text)] hover:text-indigo-400 hover:underline truncate block"
                    >
                      {workflowNameById.get(run.workflow_id) ?? run.workflow_id}
                    </Link>
                    <div className="text-[11px] text-[var(--v2a-muted)]">
                      {run.trigger_source} •{' '}
                      {new Date(run.created_at).toLocaleString()}
                    </div>
                  </div>
                  <StatusBadge status={run.status} />
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  )
}
