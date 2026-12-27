import { useState } from 'react'
import {
  compileWorkflow,
  saveWorkflowDraft,
  validateWorkflow,
} from '../api/compiler'
import type { CompileResult } from '../types/compiler'
import { WorkflowGraphPreview } from './WorkflowGraphPreview'

const DEFAULT_TIMEZONE =
  Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata'

export function WorkflowCompiler({
  initialInstruction = '',
  onDraftSaved,
}: {
  initialInstruction?: string
  onDraftSaved: (savedId?: string) => void
}) {
  const [instruction, setInstruction] = useState(initialInstruction)
  const [timezone, setTimezone] = useState(DEFAULT_TIMEZONE)
  const [clarifications, setClarifications] = useState<Record<string, string>>({})
  const [isCompiling, setIsCompiling] = useState(false)
  const [compileError, setCompileError] = useState<string | null>(null)
  const [result, setResult] = useState<CompileResult | null>(null)

  const [isSaving, setIsSaving] = useState(false)
  const [saveMessage, setSaveMessage] = useState<string | null>(null)
  const [showJson, setShowJson] = useState(false)

  const runCompile = async (
    nextClarifications: Record<string, string> = clarifications,
  ) => {
    const trimmed = instruction.trim()
    if (!trimmed) return

    setIsCompiling(true)
    setCompileError(null)
    setSaveMessage(null)

    try {
      const compiled = await compileWorkflow({
        instruction: trimmed,
        timezone: timezone.trim() || 'UTC',
        clarifications: nextClarifications,
      })
      setResult(compiled)
    } catch (err) {
      setCompileError(
        err instanceof Error ? err.message : 'Workflow compilation failed.',
      )
    } finally {
      setIsCompiling(false)
    }
  }

  const handleSaveDraft = async () => {
    if (!result || result.status !== 'compiled') return
    setIsSaving(true)
    setSaveMessage(null)
    setCompileError(null)
    try {
      const validation = await validateWorkflow(result.workflow)
      if (!validation.valid) {
        setCompileError(
          validation.errors.map((e) => `${e.path}: ${e.message}`).join('; '),
        )
        return
      }
      const saved = await saveWorkflowDraft(result.workflow)
      setSaveMessage(
        `Saved draft "${saved.name}" (v${saved.current_version_number ?? 1}).`,
      )
      onDraftSaved(saved.id)
    } catch (err) {
      setCompileError(
        err instanceof Error ? err.message : 'Failed to save workflow draft.',
      )
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          Natural-Language Workflow Compiler
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Enter a Hindi, English, or Hinglish automation command to compile a
          validated draft workflow.
        </p>

        <textarea
          rows={3}
          value={instruction}
          onChange={(e) => {
            setInstruction(e.target.value)
            setClarifications({})
          }}
          placeholder="e.g., Har Monday subah 10 baje octocat/hello-world ke open issues check karna. Agar 5 se zyada issues hain toh Telegram chat 12345 par alert bhejna."
          className="mt-3 w-full rounded-md border border-slate-300 p-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
        />

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1.5 text-xs text-slate-600">
            Timezone:
            <input
              type="text"
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-800"
            />
          </label>

          <button
            type="button"
            disabled={isCompiling || !instruction.trim()}
            onClick={() => void runCompile({})}
            className="rounded-md bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {isCompiling ? 'Compiling...' : 'Generate Workflow'}
          </button>
        </div>

        {compileError && (
          <div
            role="alert"
            className="mt-4 rounded-md border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"
          >
            {compileError}
          </div>
        )}
      </section>

      {result?.status === 'needs_clarification' && (
        <section className="rounded-lg border border-amber-200 bg-amber-50 p-5">
          <h3 className="text-sm font-semibold text-amber-900">
            Clarification Required
          </h3>
          {result.partial_summary && (
            <p className="mt-1 text-xs text-amber-800">{result.partial_summary}</p>
          )}
          <div className="mt-4 space-y-3">
            {result.questions.map((q) => (
              <div key={q.id}>
                <label className="block text-xs font-medium text-amber-900">
                  {q.question}
                </label>
                <input
                  type="text"
                  value={clarifications[q.id] ?? ''}
                  onChange={(e) =>
                    setClarifications((prev) => ({
                      ...prev,
                      [q.id]: e.target.value,
                    }))
                  }
                  className="mt-1 w-full rounded border border-amber-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
                />
              </div>
            ))}
          </div>
          <button
            type="button"
            disabled={isCompiling}
            onClick={() => void runCompile(clarifications)}
            className="mt-4 rounded-md bg-amber-700 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-amber-800 disabled:opacity-50"
          >
            {isCompiling ? 'Re-compiling...' : 'Submit Clarifications'}
          </button>
        </section>
      )}

      {result?.status === 'unsupported' && (
        <section className="rounded-lg border border-slate-300 bg-slate-100 p-5 text-sm text-slate-800">
          <h3 className="font-semibold">Unsupported Workflow Request</h3>
          <p className="mt-1 text-xs text-slate-600">{result.reason}</p>
          {result.unsupported_capabilities.length > 0 && (
            <p className="mt-2 text-xs text-slate-500">
              Unavailable:{' '}
              {result.unsupported_capabilities.map((cap) => (
                <code key={cap} className="mr-1 rounded bg-white px-1.5 py-0.5">
                  {cap}
                </code>
              ))}
            </p>
          )}
        </section>
      )}

      {result?.status === 'invalid' && (
        <section className="rounded-lg border border-rose-200 bg-rose-50 p-5 text-sm text-rose-900">
          <h3 className="font-semibold">Validation Failed</h3>
          <p className="mt-1 text-xs text-rose-700">{result.reason}</p>
          <ul className="mt-2 list-disc pl-5 text-xs text-rose-800">
            {result.errors.map((err, idx) => (
              <li key={`${err.code}-${idx}`}>
                <code>{err.path}</code>: {err.message}
              </li>
            ))}
          </ul>
        </section>
      )}

      {result?.status === 'compiled' && (
        <section className="space-y-4 rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                {result.workflow.name}
              </h3>
              <p className="mt-0.5 text-xs text-slate-600">{result.summary}</p>
            </div>
            <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-medium text-amber-800">
              {result.execution_ready
                ? 'Execution Ready'
                : 'Draft Only (Not Execution Ready)'}
            </span>
          </div>

          {result.warnings.length > 0 && (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              <ul className="list-disc pl-4">
                {result.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="grid gap-3 text-xs text-slate-600 sm:grid-cols-2">
            <div className="rounded bg-slate-50 p-3">
              <div className="font-semibold text-slate-700">Trigger</div>
              <div className="mt-1">
                {result.schedule_preview
                  ? result.schedule_preview.summary
                  : 'Manual Trigger'}
              </div>
              {result.schedule_preview &&
                result.schedule_preview.next_runs.length > 0 && (
                  <div className="mt-1 text-[11px] text-slate-500">
                    Next: {result.schedule_preview.next_runs[0]}
                  </div>
                )}
            </div>
            <div className="rounded bg-slate-50 p-3">
              <div className="font-semibold text-slate-700">
                Integrations &amp; Permissions
              </div>
              <div className="mt-1">
                Integrations:{' '}
                {result.required_integrations.join(', ') || 'None'}
              </div>
              <div className="mt-0.5">
                Permissions:{' '}
                {result.required_permissions.join(', ') || 'None'}
              </div>
            </div>
          </div>

          <WorkflowGraphPreview workflow={result.workflow} />

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={isSaving}
              onClick={() => void handleSaveDraft()}
              className="rounded-md bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {isSaving ? 'Saving...' : 'Validate & Save Draft'}
            </button>
            <button
              type="button"
              onClick={() => setShowJson((prev) => !prev)}
              className="rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              {showJson ? 'Hide JSON' : 'Show Workflow JSON'}
            </button>
          </div>

          {saveMessage && (
            <p className="text-xs font-medium text-emerald-700">{saveMessage}</p>
          )}

          {showJson && (
            <pre className="max-h-72 overflow-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100">
              {JSON.stringify(result.workflow, null, 2)}
            </pre>
          )}
        </section>
      )}
    </div>
  )
}
