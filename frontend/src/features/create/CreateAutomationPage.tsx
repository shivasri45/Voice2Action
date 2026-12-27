import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { WorkflowCompiler } from '../../components/WorkflowCompiler'
import { Card } from '../../components/ui/Primitives'
import { VoiceLab } from '../../components/VoiceLab'

export function CreateAutomationPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const initialInstruction = searchParams.get('instruction') ?? ''
  const [showVoiceLab, setShowVoiceLab] = useState(false)

  useEffect(() => {
    // Keep page focused on Capture -> Understand -> Compile -> Review -> Save
  }, [initialInstruction])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Create Automation</h2>
          <p className="text-xs text-[var(--v2a-muted)]">
            Capture → Understand → Compile → Review → Save as Draft
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowVoiceLab((v) => !v)}
          className="rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-surface)] px-3 py-1.5 text-xs font-medium text-[var(--v2a-text)] hover:bg-[var(--v2a-elevated)]"
        >
          {showVoiceLab ? 'Hide Raw Voice Lab' : 'Open Sarvam Voice Lab'}
        </button>
      </div>

      {showVoiceLab && (
        <Card className="p-5 bg-white text-slate-900">
          <VoiceLab />
        </Card>
      )}

      <Card className="p-5 bg-white text-slate-900">
        <WorkflowCompiler
          initialInstruction={initialInstruction}
          onDraftSaved={(savedId) => {
            if (savedId) {
              navigate(`/workflows/${savedId}`)
            } else {
              navigate('/workflows')
            }
          }}
        />
      </Card>
    </div>
  )
}
