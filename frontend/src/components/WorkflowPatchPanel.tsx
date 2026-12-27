import { useCallback, useEffect, useState } from 'react'
import { transcribeAudio } from '../api/ai'
import {
  commitWorkflowPatch,
  listWorkflowVersions,
  previewWorkflowPatch,
  restoreWorkflowVersion,
} from '../api/innovations'
import type {
  PatchPreviewResponse,
  WorkflowVersionItem,
} from '../types/innovations'
import type { WorkflowDetail } from '../types/runs'
import { WorkflowGraphPreview } from './WorkflowGraphPreview'

export function WorkflowPatchPanel({
  detail,
  onWorkflowUpdated,
}: {
  detail: WorkflowDetail
  onWorkflowUpdated: () => Promise<void>
}) {
  const [instruction, setInstruction] = useState('')
  const [clarifications, setClarifications] = useState<Record<string, string>>({})
  const [isRecording, setIsRecording] = useState(false)
  const [mediaRecorder, setMediaRecorder] = useState<MediaRecorder | null>(null)
  const [isPreviewing, setIsPreviewing] = useState(false)
  const [isCommitting, setIsCommitting] = useState(false)
  const [preview, setPreview] = useState<PatchPreviewResponse | null>(null)
  const [versions, setVersions] = useState<WorkflowVersionItem[]>([])
  const [restoringId, setRestoringId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  const loadVersions = useCallback(async () => {
    try {
      const res = await listWorkflowVersions(detail.id, 20)
      setVersions(res.items)
    } catch {
      // Ignore version list failure here; main monitor shows errors
    }
  }, [detail.id])

  useEffect(() => {
    void loadVersions()
  }, [loadVersions])

  const handleToggleRecord = async () => {
    if (isRecording && mediaRecorder) {
      mediaRecorder.stop()
      setIsRecording(false)
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const recorder = new MediaRecorder(stream)
      const chunks: BlobPart[] = []
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data)
      }
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop())
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
        try {
          const res = await transcribeAudio(blob, 'patch-command.webm', {
            mode: 'codemix',
          })
          setInstruction(res.transcript)
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Transcription failed.')
        }
      }
      recorder.start()
      setMediaRecorder(recorder)
      setIsRecording(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Microphone access denied.')
    }
  }

  const handlePreview = async () => {
    if (!instruction.trim()) return
    setIsPreviewing(true)
    setError(null)
    setSuccessMsg(null)
    try {
      const res = await previewWorkflowPatch(detail.id, {
        instruction: instruction.trim(),
        base_version_id: detail.current_version_id ?? undefined,
        clarifications,
      })
      setPreview(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to preview patch.')
    } finally {
      setIsPreviewing(false)
    }
  }

  const handleCommit = async () => {
    if (!preview?.proposal_id) return
    setIsCommitting(true)
    setError(null)
    try {
      const updated = await commitWorkflowPatch(detail.id, preview.proposal_id)
      setPreview(null)
      setInstruction('')
      setClarifications({})
      setSuccessMsg(
        `Saved version v${updated.current_version_number ?? '?'}. Re-approval is required before running or resuming schedule.`,
      )
      await onWorkflowUpdated()
      await loadVersions()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to commit patch.')
    } finally {
      setIsCommitting(false)
    }
  }

  const handleRestore = async (versionId: string, versionNum: number) => {
    setRestoringId(versionId)
    setError(null)
    setSuccessMsg(null)
    try {
      const updated = await restoreWorkflowVersion(detail.id, versionId)
      setSuccessMsg(
        `Restored v${versionNum} into new immutable version v${updated.current_version_number ?? '?'}.`,
      )
      await onWorkflowUpdated()
      await loadVersions()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to restore version.')
    } finally {
      setRestoringId(null)
    }
  }

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-4">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">
            Edit Workflow with Voice or Text (Hindi / English / Hinglish)
          </h2>
          <p className="text-xs text-slate-500">
            Describe only the changes you want (e.g., &ldquo;Monday ki jagah Friday kar do aur limit 10 kar do&rdquo;).
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <textarea
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            rows={2}
            placeholder="Type or record modification instruction..."
            className="flex-1 rounded-md border border-slate-300 p-2 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
          />
          <div className="flex flex-col gap-2">
            <button
              type="button"
              onClick={() => void handleToggleRecord()}
              className={`rounded-md px-3 py-1.5 text-xs font-medium ${
                isRecording
                  ? 'bg-rose-600 text-white'
                  : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              {isRecording ? 'Stop Recording' : 'Record Voice'}
            </button>
            <button
              type="button"
              onClick={() => void handlePreview()}
              disabled={isPreviewing || !instruction.trim()}
              className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:bg-slate-300"
            >
              {isPreviewing ? 'Generating...' : 'Preview Patch'}
            </button>
          </div>
        </div>

        {error && (
          <div className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
            {error}
          </div>
        )}
        {successMsg && (
          <div className="rounded border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
            {successMsg}
          </div>
        )}

        {preview && preview.status === 'needs_clarification' && (
          <div className="rounded border border-amber-200 bg-amber-50 p-3 space-y-2 text-xs">
            <div className="font-semibold text-amber-900">Clarification Required</div>
            {preview.questions.map((q) => (
              <div key={q.id} className="space-y-1">
                <label className="block text-amber-800">{q.question}</label>
                <input
                  type="text"
                  value={clarifications[q.id] ?? ''}
                  onChange={(e) =>
                    setClarifications((prev) => ({ ...prev, [q.id]: e.target.value }))
                  }
                  className="w-full rounded border border-amber-300 bg-white px-2 py-1 text-xs"
                />
              </div>
            ))}
            <button
              type="button"
              onClick={() => void handlePreview()}
              className="rounded bg-amber-700 px-3 py-1 text-xs font-medium text-white"
            >
              Re-generate Patch
            </button>
          </div>
        )}

        {preview && (preview.status === 'invalid' || preview.status === 'unsupported') && (
          <div className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800 space-y-1">
            <div className="font-semibold">Patch Rejected ({preview.status})</div>
            {preview.reason && <div>{preview.reason}</div>}
            {preview.validation_errors.map((errItem, idx) => (
              <div key={idx}>
                {errItem.path}: {errItem.message}
              </div>
            ))}
          </div>
        )}

        {preview && preview.status === 'ready' && preview.diff && preview.proposed_definition && (
          <div className="space-y-4 border-t border-slate-200 pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Proposed Semantic Diff (Base v{preview.base_version_number})
                </h3>
                <p className="text-xs text-slate-600">{preview.summary}</p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPreview(null)}
                  className="rounded border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Discard
                </button>
                <button
                  type="button"
                  onClick={() => void handleCommit()}
                  disabled={isCommitting}
                  className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:bg-slate-300"
                >
                  {isCommitting ? 'Saving...' : 'Confirm & Save New Version'}
                </button>
              </div>
            </div>

            {preview.warnings.length > 0 && (
              <div className="rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 space-y-1">
                {preview.warnings.map((w, i) => (
                  <div key={i}>• {w}</div>
                ))}
              </div>
            )}

            <ul className="space-y-1 text-xs">
              {preview.diff.changes.map((c, idx) => (
                <li
                  key={idx}
                  className="rounded border border-slate-200 bg-slate-50 px-3 py-2"
                >
                  <span className="font-semibold uppercase text-indigo-700 mr-2">
                    {c.category}
                  </span>
                  <span className="text-slate-800">{c.summary}</span>
                </li>
              ))}
            </ul>

            <div>
              <div className="mb-2 text-xs font-semibold text-slate-700">
                Proposed Graph (Green=Added, Amber=Modified, Neutral=Unchanged)
              </div>
              <WorkflowGraphPreview
                workflow={preview.proposed_definition}
                diffStatuses={preview.diff.node_diff_status}
              />
            </div>
          </div>
        )}
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">
          Immutable Version History ({versions.length})
        </h2>
        <div className="space-y-2 text-xs">
          {versions.map((ver) => {
            const isCurrent = ver.id === detail.current_version_id
            return (
              <div
                key={ver.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 px-3 py-2"
              >
                <div>
                  <span className="font-semibold text-slate-900">
                    v{ver.version_number}
                  </span>{' '}
                  {isCurrent && (
                    <span className="ml-1 rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">
                      Current
                    </span>
                  )}
                  <span className="ml-2 text-slate-500">
                    {new Date(ver.created_at).toLocaleString()}
                  </span>
                </div>
                {!isCurrent && (
                  <button
                    type="button"
                    onClick={() => void handleRestore(ver.id, ver.version_number)}
                    disabled={restoringId === ver.id}
                    className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    {restoringId === ver.id ? 'Restoring...' : 'Restore as New Version'}
                  </button>
                )}
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
