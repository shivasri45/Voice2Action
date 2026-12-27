import { useNavigate, useParams } from 'react-router-dom'
import { WorkflowExecutionMonitor } from '../../components/WorkflowExecutionMonitor'
import { ErrorBanner } from '../../components/ui/Primitives'

export function WorkflowStudioPage() {
  const { workflowId } = useParams<{ workflowId: string }>()
  const navigate = useNavigate()

  if (!workflowId) {
    return <ErrorBanner message="Missing workflow ID in route." />
  }

  return (
    <div className="rounded-xl border border-[var(--v2a-border)] bg-white p-5 text-slate-900">
      <WorkflowExecutionMonitor
        workflowId={workflowId}
        onBack={() => navigate('/workflows')}
      />
    </div>
  )
}
