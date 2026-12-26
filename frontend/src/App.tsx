import { useCallback, useEffect, useState } from 'react'
import { API_BASE_URL } from './api/client'
import { fetchHealth, fetchReadiness, listWorkflows } from './api/workflows'
import { IntegrationsDashboard } from './components/IntegrationsDashboard'
import { VoiceLab } from './components/VoiceLab'
import { WorkflowCompiler } from './components/WorkflowCompiler'
import { WorkflowExecutionMonitor } from './components/WorkflowExecutionMonitor'
import type { WorkflowSummary } from './types/workflow'

type ActiveTab = 'workflows' | 'compiler' | 'voice-lab' | 'integrations'

type ConnectivityState =
  | { status: 'checking' }
  | { status: 'connected'; environment: string; database: string }
  | { status: 'degraded'; message: string }
  | { status: 'disconnected'; message: string }

function formatTimestamp(iso: string): string {
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) {
    return iso
  }
  return parsed.toLocaleString()
}

export function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>('workflows')
  const [connectivity, setConnectivity] = useState<ConnectivityState>({
    status: 'checking',
  })
  const [workflows, setWorkflows] = useState<WorkflowSummary[]>([])
  const [total, setTotal] = useState<number>(0)
  const [isLoading, setIsLoading] = useState<boolean>(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string | null>(null)

  const loadData = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    setConnectivity({ status: 'checking' })

    try {
      const [health, readiness] = await Promise.all([
        fetchHealth(),
        fetchReadiness().catch(() => null),
      ])

      if (readiness && readiness.status === 'ready') {
        setConnectivity({
          status: 'connected',
          environment: health.environment,
          database: readiness.database,
        })
      } else {
        setConnectivity({
          status: 'degraded',
          message: 'API reachable, database unavailable',
        })
      }

      const data = await listWorkflows({ limit: 50, offset: 0 })
      setWorkflows(data.items)
      setTotal(data.total)
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Unable to reach backend API.'
      setConnectivity({ status: 'disconnected', message })
      setError(message)
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadData()
  }, [loadData])

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-6">
            <div>
              <span className="text-lg font-semibold tracking-tight text-slate-900">
                Voice2Action
              </span>
              <span className="ml-2 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
                Phase 6
              </span>
            </div>
            <nav aria-label="Main navigation" className="flex items-center gap-4 text-sm">
              <button
                type="button"
                onClick={() => setActiveTab('workflows')}
                className={
                  activeTab === 'workflows'
                    ? 'font-medium text-indigo-600 underline underline-offset-4'
                    : 'text-slate-600 hover:text-slate-900'
                }
              >
                Workflows
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('compiler')}
                className={
                  activeTab === 'compiler'
                    ? 'font-medium text-indigo-600 underline underline-offset-4'
                    : 'text-slate-600 hover:text-slate-900'
                }
              >
                Compiler
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('voice-lab')}
                className={
                  activeTab === 'voice-lab'
                    ? 'font-medium text-indigo-600 underline underline-offset-4'
                    : 'text-slate-600 hover:text-slate-900'
                }
              >
                Voice Lab
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('integrations')}
                className={
                  activeTab === 'integrations'
                    ? 'font-medium text-indigo-600 underline underline-offset-4'
                    : 'text-slate-600 hover:text-slate-900'
                }
              >
                Integrations
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <ConnectivityBadge connectivity={connectivity} />
            <button
              type="button"
              onClick={() => void loadData()}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-xs transition hover:bg-slate-50 focus:outline-2 focus:outline-indigo-600"
            >
              Refresh
            </button>
          </div>
        </div>
      </header>

      <main id="workflows" className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
        {activeTab === 'compiler' ? (
          <div>
            <div className="mb-6">
              <h1 className="text-2xl font-semibold text-slate-900">
                Workflow Compiler
              </h1>
              <p className="mt-1 text-sm text-slate-600">
                Compile natural-language commands into validated draft DAGs.
              </p>
            </div>
            <WorkflowCompiler onDraftSaved={() => void loadData()} />
          </div>
        ) : activeTab === 'integrations' ? (
          <div>
            <div className="mb-6">
              <h1 className="text-2xl font-semibold text-slate-900">
                Integrations &amp; Tool Lab
              </h1>
              <p className="mt-1 text-sm text-slate-600">
                Verify provider connectivity and test individual registered tools.
              </p>
            </div>
            <IntegrationsDashboard />
          </div>
        ) : activeTab === 'voice-lab' ? (
          <div>
            <div className="mb-6">
              <h1 className="text-2xl font-semibold text-slate-900">Voice Lab</h1>
              <p className="mt-1 text-sm text-slate-600">
                Verify end-to-end Sarvam Saaras, LLM, and Bulbul integration.
              </p>
            </div>
            <VoiceLab />
          </div>
        ) : selectedWorkflowId ? (
          <WorkflowExecutionMonitor
            workflowId={selectedWorkflowId}
            onBack={() => setSelectedWorkflowId(null)}
          />
        ) : (
          <>
            <div className="mb-6 flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Workflows</h1>
            <p className="mt-1 text-sm text-slate-600">
              Persistent workflow definitions registered in{' '}
              <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-700">
                {API_BASE_URL}
              </code>
              .
            </p>
          </div>
          {!isLoading && !error && (
            <span className="text-sm text-slate-500">
              {total} {total === 1 ? 'workflow' : 'workflows'}
            </span>
          )}
        </div>

        {isLoading ? (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500"
          >
            Loading workflows from backend...
          </div>
        ) : error ? (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 p-6 text-sm text-rose-900"
          >
            <p className="font-medium">Failed to load workflows</p>
            <p className="mt-1 text-rose-700">{error}</p>
            <button
              type="button"
              onClick={() => void loadData()}
              className="mt-4 rounded-md bg-rose-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-800"
            >
              Retry
            </button>
          </div>
        ) : workflows.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 bg-white p-10 text-center">
            <h2 className="text-base font-medium text-slate-900">No workflows yet</h2>
            <p className="mt-1 text-sm text-slate-600">
              Create a draft workflow via{' '}
              <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">
                POST /api/v1/workflows
              </code>{' '}
              or the interactive API docs at{' '}
              <a
                href={`${API_BASE_URL}/docs`}
                target="_blank"
                rel="noreferrer"
                className="font-medium text-indigo-600 hover:underline"
              >
                /docs
              </a>
              .
            </p>
          </div>
        ) : selectedWorkflowId ? (
          <WorkflowExecutionMonitor
            workflowId={selectedWorkflowId}
            onBack={() => setSelectedWorkflowId(null)}
          />
        ) : (
          <div className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xs">
            <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-4 py-3">
                    Name
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Status
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Version
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Updated
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {workflows.map((wf) => (
                  <tr
                    key={wf.id}
                    onClick={() => setSelectedWorkflowId(wf.id)}
                    className="cursor-pointer hover:bg-slate-50"
                  >
                    <td className="px-4 py-3">
                      <div className="font-medium text-indigo-600 hover:underline">
                        {wf.name}
                      </div>
                      {wf.description && (
                        <div className="mt-0.5 text-xs text-slate-500">
                          {wf.description}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium capitalize text-slate-700">
                        {wf.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-600">
                      {wf.current_version_number !== null
                        ? `v${wf.current_version_number}`
                        : '—'}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {formatTimestamp(wf.updated_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
          </>
        )}
      </main>
    </div>
  )
}

function ConnectivityBadge({ connectivity }: { connectivity: ConnectivityState }) {
  if (connectivity.status === 'checking') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">
        <span className="h-2 w-2 rounded-full bg-slate-400" aria-hidden="true" />
        Checking API...
      </span>
    )
  }

  if (connectivity.status === 'connected') {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700"
        title={`Environment: ${connectivity.environment}, DB: ${connectivity.database}`}
      >
        <span className="h-2 w-2 rounded-full bg-emerald-500" aria-hidden="true" />
        Backend Connected
      </span>
    )
  }

  if (connectivity.status === 'degraded') {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800"
        title={connectivity.message}
      >
        <span className="h-2 w-2 rounded-full bg-amber-500" aria-hidden="true" />
        DB Unavailable
      </span>
    )
  }

  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700"
      title={connectivity.message}
    >
      <span className="h-2 w-2 rounded-full bg-rose-500" aria-hidden="true" />
      Backend Offline
    </span>
  )
}

export default App
