import { useCallback, useEffect, useState } from 'react'
import {
  confirmToolTest,
  listIntegrations,
  testIntegration,
  testTool,
} from '../api/integrations'
import type {
  IntegrationStatusItem,
  ToolConfirmResponse,
  ToolResult,
  ToolStatus,
} from '../types/integrations'

function statusLabel(status: ToolStatus): { text: string; classes: string } {
  switch (status) {
    case 'available':
      return { text: 'Connected / Available', classes: 'bg-emerald-50 text-emerald-700' }
    case 'configured_unverified':
      return { text: 'Configured — Unverified', classes: 'bg-amber-50 text-amber-800' }
    case 'unavailable':
      return { text: 'Connection Failed', classes: 'bg-rose-50 text-rose-700' }
    case 'implemented_unconfigured':
      return { text: 'Not Configured', classes: 'bg-slate-100 text-slate-700' }
    default:
      return { text: 'Planned', classes: 'bg-slate-100 text-slate-600' }
  }
}

export function IntegrationsDashboard() {
  const [integrations, setIntegrations] = useState<IntegrationStatusItem[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [testingId, setTestingId] = useState<string | null>(null)

  const [selectedTool, setSelectedTool] = useState('utility.current_datetime')
  const [paramsJson, setParamsJson] = useState('{"timezone": "Asia/Kolkata"}')
  const [isRunningTool, setIsRunningTool] = useState(false)
  const [toolError, setToolError] = useState<string | null>(null)
  const [toolResult, setToolResult] = useState<ToolResult | null>(null)
  const [pendingConfirm, setPendingConfirm] = useState<ToolConfirmResponse | null>(null)

  const load = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      setIntegrations(await listIntegrations())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load integrations.')
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const handleVerify = async (id: IntegrationStatusItem['id']) => {
    setTestingId(id)
    try {
      const updated = await testIntegration(id)
      setIntegrations((prev) => prev.map((item) => (item.id === id ? updated : item)))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed.')
    } finally {
      setTestingId(null)
    }
  }

  const handleToolSelect = (toolId: string) => {
    setSelectedTool(toolId)
    setPendingConfirm(null)
    setToolResult(null)
    setToolError(null)
    if (toolId === 'utility.current_datetime') {
      setParamsJson('{"timezone": "Asia/Kolkata"}')
    } else if (toolId === 'utility.create_text_report') {
      setParamsJson(
        '{"title": "Sample Report", "sections": [{"heading": "Summary", "content": "All systems operational."}]}',
      )
    } else if (toolId === 'github.list_repositories') {
      setParamsJson('{"limit": 5}')
    } else if (toolId === 'github.list_open_issues') {
      setParamsJson('{"owner": "octocat", "repository": "hello-world", "limit": 10}')
    } else if (toolId === 'ai.summarize') {
      setParamsJson('{"text": "Voice2Action converts voice commands into safe workflows.", "language": "en-IN"}')
    } else if (toolId === 'telegram.send_message') {
      setParamsJson('{"message": "Test notification from Voice2Action Tool Lab."}')
    }
  }

  const handleRunTool = async () => {
    setToolError(null)
    setToolResult(null)
    let parsed: Record<string, unknown>
    try {
      parsed = JSON.parse(paramsJson) as Record<string, unknown>
    } catch {
      setToolError('Parameters must be valid JSON.')
      return
    }

    if (selectedTool === 'telegram.send_message' && !pendingConfirm) {
      setIsRunningTool(true)
      try {
        const confirm = await confirmToolTest(selectedTool, parsed)
        setPendingConfirm(confirm)
      } catch (err) {
        setToolError(err instanceof Error ? err.message : 'Failed to prepare confirmation.')
      } finally {
        setIsRunningTool(false)
      }
      return
    }

    setIsRunningTool(true)
    try {
      const res = await testTool(
        selectedTool,
        parsed,
        pendingConfirm?.confirmation_token,
      )
      setToolResult(res)
      setPendingConfirm(null)
    } catch (err) {
      setToolError(err instanceof Error ? err.message : 'Tool invocation failed.')
    } finally {
      setIsRunningTool(false)
    }
  }

  return (
    <div className="space-y-8">
      <section>
        <div className="mb-4 flex items-center justify-between">
          <p className="text-xs text-slate-600">
            Credentials are configured server-side in <code>backend/.env</code> and never
            exposed to the browser.
          </p>
          <button
            type="button"
            onClick={() => void load()}
            className="rounded border border-slate-300 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Refresh
          </button>
        </div>

        {isLoading ? (
          <div className="rounded-lg border border-slate-200 bg-white p-6 text-center text-sm text-slate-500">
            Loading integration statuses...
          </div>
        ) : error ? (
          <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800">
            {error}
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            {integrations.map((item) => {
              const badge = statusLabel(item.status)
              return (
                <div
                  key={item.id}
                  className="flex flex-col justify-between rounded-lg border border-slate-200 bg-white p-4 shadow-xs"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-sm font-semibold text-slate-900">
                        {item.display_name}
                      </h3>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${badge.classes}`}
                      >
                        {badge.text}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{item.description}</p>
                    <p className="mt-2 text-[11px] text-slate-500">
                      Setup: <code>{item.setup_hint}</code>
                    </p>
                    <p className="mt-1 text-[11px] text-slate-500">
                      Tools: {item.tools.join(', ')}
                    </p>
                    {item.last_error && (
                      <p className="mt-2 text-xs text-rose-700">{item.last_error}</p>
                    )}
                    {item.last_verified_at && (
                      <p className="mt-1 text-[11px] text-slate-400">
                        Last checked: {new Date(item.last_verified_at).toLocaleString()}
                      </p>
                    )}
                  </div>

                  <div className="mt-4">
                    <button
                      type="button"
                      disabled={testingId === item.id}
                      onClick={() => void handleVerify(item.id)}
                      className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                      {testingId === item.id ? 'Verifying...' : 'Verify Connection'}
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          Local Tool Lab
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Requires <code>ENABLE_LOCAL_TOOL_TESTING=true</code> in{' '}
          <code>backend/.env</code>. Telegram requires explicit confirmation.
        </p>

        <div className="mt-4 space-y-3">
          <label className="block text-xs font-medium text-slate-700">
            Tool
            <select
              value={selectedTool}
              onChange={(e) => handleToolSelect(e.target.value)}
              className="mt-1 block w-full max-w-sm rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
            >
              <option value="utility.current_datetime">utility.current_datetime</option>
              <option value="utility.create_text_report">utility.create_text_report</option>
              <option value="github.list_repositories">github.list_repositories</option>
              <option value="github.list_open_issues">github.list_open_issues</option>
              <option value="ai.summarize">ai.summarize</option>
              <option value="telegram.send_message">telegram.send_message</option>
            </select>
          </label>

          <label className="block text-xs font-medium text-slate-700">
            Parameters (JSON)
            <textarea
              rows={3}
              value={paramsJson}
              onChange={(e) => {
                setParamsJson(e.target.value)
                setPendingConfirm(null)
              }}
              className="mt-1 w-full rounded border border-slate-300 p-2 font-mono text-xs text-slate-900"
            />
          </label>

          {pendingConfirm && (
            <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
              <p className="font-semibold">Confirm External Telegram Message</p>
              <p className="mt-1">
                Approved chat destination: <code>{pendingConfirm.destination || '(not set)'}</code>
              </p>
              <p className="mt-1">Click &ldquo;Confirm &amp; Send&rdquo; to dispatch this message.</p>
            </div>
          )}

          <button
            type="button"
            disabled={isRunningTool}
            onClick={() => void handleRunTool()}
            className="rounded-md bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {isRunningTool
              ? 'Running...'
              : pendingConfirm
                ? 'Confirm & Send'
                : 'Test Tool'}
          </button>

          {toolError && (
            <div role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
              {toolError}
            </div>
          )}

          {toolResult && (
            <pre className="max-h-72 overflow-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100">
              {JSON.stringify(toolResult, null, 2)}
            </pre>
          )}
        </div>
      </section>
    </div>
  )
}
