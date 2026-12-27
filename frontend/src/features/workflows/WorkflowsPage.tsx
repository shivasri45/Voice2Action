import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, ExternalLink, Search, Workflow as WorkflowIcon } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { archiveWorkflow, listWorkflows } from '../../api/workflows'
import {
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  SkeletonCard,
  StatusBadge,
} from '../../components/ui/Primitives'
import type { WorkflowStatus, WorkflowSummary } from '../../types/workflow'

export function WorkflowsPage() {
  const queryClient = useQueryClient()
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | WorkflowStatus>('all')
  const [includeArchived, setIncludeArchived] = useState(false)
  const [sortBy, setSortBy] = useState<'updated' | 'created'>('updated')
  const [archiveTarget, setArchiveTarget] = useState<WorkflowSummary | null>(null)

  const workflowsQuery = useQuery({
    queryKey: ['workflows', includeArchived],
    queryFn: () => listWorkflows({ limit: 100, offset: 0, includeArchived }),
  })

  const archiveMutation = useMutation({
    mutationFn: (id: string) => archiveWorkflow(id),
    onSuccess: async () => {
      setArchiveTarget(null)
      await queryClient.invalidateQueries({ queryKey: ['workflows'] })
      await queryClient.invalidateQueries({ queryKey: ['dashboard-workflows'] })
    },
  })

  const filtered = useMemo(() => {
    const items = workflowsQuery.data?.items ?? []
    return items
      .filter((wf) => {
        if (statusFilter !== 'all' && wf.status !== statusFilter) return false
        if (
          search.trim() &&
          !wf.name.toLowerCase().includes(search.trim().toLowerCase())
        ) {
          return false
        }
        return true
      })
      .sort((a, b) => {
        const key = sortBy === 'updated' ? 'updated_at' : 'created_at'
        return new Date(b[key]).getTime() - new Date(a[key]).getTime()
      })
  }, [workflowsQuery.data, search, statusFilter, sortBy])

  return (
    <div className="space-y-5">
      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[200px]">
            <Search
              className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-[var(--v2a-muted)]"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search workflows by name..."
              aria-label="Search workflows"
              className="w-full rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] py-1.5 pl-9 pr-3 text-xs text-[var(--v2a-text)] placeholder:text-[var(--v2a-muted)] focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) =>
              setStatusFilter(e.target.value as 'all' | WorkflowStatus)
            }
            aria-label="Filter by status"
            className="rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-1.5 text-xs text-[var(--v2a-text)]"
          >
            <option value="all">All Statuses</option>
            <option value="draft">Draft</option>
            <option value="active">Active</option>
            <option value="paused">Paused</option>
            <option value="archived">Archived</option>
          </select>

          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as 'updated' | 'created')}
            aria-label="Sort workflows"
            className="rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-1.5 text-xs text-[var(--v2a-text)]"
          >
            <option value="updated">Sort: Recently Updated</option>
            <option value="created">Sort: Created Date</option>
          </select>

          <label className="flex items-center gap-2 text-xs text-[var(--v2a-muted)]">
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => setIncludeArchived(e.target.checked)}
            />
            Show archived
          </label>
        </div>
      </Card>

      {workflowsQuery.isLoading ? (
        <SkeletonCard />
      ) : workflowsQuery.isError ? (
        <ErrorBanner
          message="Failed to load workflows."
          onRetry={() => void workflowsQuery.refetch()}
        />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={<WorkflowIcon className="h-8 w-8" />}
          title="No matching workflows"
          description="Try adjusting your filters or create a new workflow with Voice."
          action={
            <Link
              to="/create"
              className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700"
            >
              Create Automation
            </Link>
          }
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-[var(--v2a-border)] text-left text-xs">
              <thead className="bg-[var(--v2a-elevated)] text-[11px] uppercase tracking-wider text-[var(--v2a-muted)]">
                <tr>
                  <th className="px-4 py-3">Workflow</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Version</th>
                  <th className="px-4 py-3">Updated</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--v2a-border)]">
                {filtered.map((wf) => (
                  <tr key={wf.id} className="hover:bg-[var(--v2a-elevated)]/60">
                    <td className="px-4 py-3">
                      <Link
                        to={`/workflows/${wf.id}`}
                        className="font-semibold text-[var(--v2a-text)] hover:text-indigo-400 hover:underline"
                      >
                        {wf.name}
                      </Link>
                      {wf.description && (
                        <div className="mt-0.5 text-[11px] text-[var(--v2a-muted)] line-clamp-1">
                          {wf.description}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={wf.status} />
                    </td>
                    <td className="px-4 py-3 font-mono text-[var(--v2a-muted)]">
                      v{wf.current_version_number ?? 1}
                    </td>
                    <td className="px-4 py-3 text-[var(--v2a-muted)]">
                      {new Date(wf.updated_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-2">
                        <Link
                          to={`/workflows/${wf.id}`}
                          className="inline-flex items-center gap-1 rounded-md border border-[var(--v2a-border)] px-2.5 py-1 text-[11px] font-medium hover:bg-[var(--v2a-elevated)]"
                        >
                          <span>Open Studio</span>
                          <ExternalLink className="h-3 w-3" aria-hidden="true" />
                        </Link>
                        {wf.status !== 'archived' && (
                          <button
                            type="button"
                            onClick={() => setArchiveTarget(wf)}
                            aria-label={`Archive ${wf.name}`}
                            className="rounded-md border border-rose-500/30 p-1.5 text-rose-400 hover:bg-rose-500/10"
                          >
                            <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <ConfirmDialog
        open={archiveTarget !== null}
        title="Archive workflow?"
        description={`Archiving "${archiveTarget?.name ?? ''}" will disable any active schedule and prevent future runs. Historical runs remain accessible.`}
        confirmLabel="Archive Workflow"
        danger
        isPending={archiveMutation.isPending}
        onCancel={() => setArchiveTarget(null)}
        onConfirm={() => {
          if (archiveTarget) archiveMutation.mutate(archiveTarget.id)
        }}
      />
    </div>
  )
}
