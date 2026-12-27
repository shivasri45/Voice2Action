import { useQuery } from '@tanstack/react-query'
import { ExternalLink, History as HistoryIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { listAllRuns } from '../../api/runs'
import { listWorkflows } from '../../api/workflows'
import {
  Card,
  EmptyState,
  ErrorBanner,
  SkeletonCard,
  StatusBadge,
} from '../../components/ui/Primitives'

export function ExecutionHistoryPage() {
  const [workflowId, setWorkflowId] = useState('')
  const [status, setStatus] = useState('')
  const [triggerSource, setTriggerSource] = useState('')
  const [offset, setOffset] = useState(0)
  const limit = 20

  const workflowsQuery = useQuery({
    queryKey: ['history-workflows'],
    queryFn: () => listWorkflows({ limit: 100, offset: 0, includeArchived: true }),
  })

  const runsQuery = useQuery({
    queryKey: ['execution-history', workflowId, status, triggerSource, offset],
    queryFn: () =>
      listAllRuns({
        workflowId: workflowId || undefined,
        status: status || undefined,
        triggerSource: triggerSource || undefined,
        limit,
        offset,
      }),
  })

  const workflows = workflowsQuery.data?.items ?? []
  const wfNames = new Map(workflows.map((w) => [w.id, w.name]))
  const runs = runsQuery.data?.items ?? []
  const total = runsQuery.data?.total ?? 0

  return (
    <div className="space-y-5">
      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <select
            value={workflowId}
            onChange={(e) => {
              setWorkflowId(e.target.value)
              setOffset(0)
            }}
            aria-label="Filter by workflow"
            className="rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-1.5 text-[var(--v2a-text)]"
          >
            <option value="">All Workflows</option>
            {workflows.map((wf) => (
              <option key={wf.id} value={wf.id}>
                {wf.name}
              </option>
            ))}
          </select>

          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value)
              setOffset(0)
            }}
            aria-label="Filter by execution status"
            className="rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-1.5 text-[var(--v2a-text)]"
          >
            <option value="">All Statuses</option>
            <option value="succeeded">Succeeded</option>
            <option value="failed">Failed</option>
            <option value="running">Running</option>
            <option value="pending">Pending</option>
            <option value="cancelled">Cancelled</option>
            <option value="indeterminate">Indeterminate</option>
            <option value="interrupted">Interrupted</option>
          </select>

          <select
            value={triggerSource}
            onChange={(e) => {
              setTriggerSource(e.target.value)
              setOffset(0)
            }}
            aria-label="Filter by trigger source"
            className="rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-1.5 text-[var(--v2a-text)]"
          >
            <option value="">All Triggers</option>
            <option value="manual">Manual</option>
            <option value="scheduled">Scheduled</option>
          </select>
        </div>
      </Card>

      {runsQuery.isLoading ? (
        <SkeletonCard />
      ) : runsQuery.isError ? (
        <ErrorBanner
          message="Failed to load execution history."
          onRetry={() => void runsQuery.refetch()}
        />
      ) : runs.length === 0 ? (
        <EmptyState
          icon={<HistoryIcon className="h-8 w-8" />}
          title="No execution runs found"
          description="Try clearing filters or execute an approved workflow."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-[var(--v2a-border)] text-left text-xs">
              <thead className="bg-[var(--v2a-elevated)] text-[11px] uppercase tracking-wider text-[var(--v2a-muted)]">
                <tr>
                  <th className="px-4 py-3">Workflow</th>
                  <th className="px-4 py-3">Trigger</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-4 py-3">Duration</th>
                  <th className="px-4 py-3 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--v2a-border)]">
                {runs.map((run) => {
                  const durationMs =
                    run.started_at && run.completed_at
                      ? Math.max(
                          0,
                          new Date(run.completed_at).getTime() -
                            new Date(run.started_at).getTime(),
                        )
                      : null
                  return (
                    <tr key={run.id} className="hover:bg-[var(--v2a-elevated)]/60">
                      <td className="px-4 py-3">
                        <div className="font-medium text-[var(--v2a-text)]">
                          {wfNames.get(run.workflow_id) ?? run.workflow_id}
                        </div>
                        <div className="font-mono text-[10px] text-[var(--v2a-muted)]">
                          {run.id}
                        </div>
                      </td>
                      <td className="px-4 py-3 capitalize text-[var(--v2a-muted)]">
                        {run.trigger_source}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={run.status} />
                      </td>
                      <td className="px-4 py-3 text-[var(--v2a-muted)]">
                        {new Date(run.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3 font-mono text-[var(--v2a-muted)]">
                        {durationMs !== null ? `${durationMs}ms` : '—'}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Link
                          to={`/workflows/${run.workflow_id}`}
                          className="inline-flex items-center gap-1 rounded-md border border-[var(--v2a-border)] px-2.5 py-1 text-[11px] font-medium hover:bg-[var(--v2a-elevated)]"
                        >
                          <span>View Studio</span>
                          <ExternalLink className="h-3 w-3" aria-hidden="true" />
                        </Link>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-[var(--v2a-border)] px-4 py-3 text-xs text-[var(--v2a-muted)]">
            <span>
              Showing {offset + 1}–{Math.min(offset + limit, total)} of {total}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                className="rounded border border-[var(--v2a-border)] px-2.5 py-1 disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + limit >= total}
                onClick={() => setOffset(offset + limit)}
                className="rounded border border-[var(--v2a-border)] px-2.5 py-1 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}
