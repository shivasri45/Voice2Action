import type { ReactNode } from 'react'
import { AlertCircle, CheckCircle2, Clock, HelpCircle, PauseCircle, XCircle } from 'lucide-react'

export function Card({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  return (
    <div
      className={`rounded-xl border border-[var(--v2a-border)] bg-[var(--v2a-surface)] ${className}`}
    >
      {children}
    </div>
  )
}

export function StatusBadge({
  status,
}: {
  status: string
}) {
  const norm = status.toLowerCase()
  let tone = 'bg-slate-800/80 text-slate-300 border-slate-700'
  let icon = <Clock className="h-3 w-3" aria-hidden="true" />

  if (['succeeded', 'active', 'available', 'dispatched', 'would_succeed', 'would_execute'].includes(norm)) {
    tone = 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
    icon = <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
  } else if (['running', 'pending', 'scheduled'].includes(norm)) {
    tone = 'bg-sky-500/15 text-sky-400 border-sky-500/30'
    icon = <Clock className="h-3 w-3" aria-hidden="true" />
  } else if (['failed', 'unavailable', 'blocked', 'would_fail'].includes(norm)) {
    tone = 'bg-rose-500/15 text-rose-400 border-rose-500/30'
    icon = <XCircle className="h-3 w-3" aria-hidden="true" />
  } else if (['indeterminate', 'interrupted', 'configured_unverified', 'missed'].includes(norm)) {
    tone = 'bg-amber-500/15 text-amber-400 border-amber-500/30'
    icon = <HelpCircle className="h-3 w-3" aria-hidden="true" />
  } else if (['paused', 'skipped', 'would_skip', 'cancelled', 'disabled'].includes(norm)) {
    tone = 'bg-slate-500/15 text-slate-400 border-slate-500/30'
    icon = <PauseCircle className="h-3 w-3" aria-hidden="true" />
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${tone}`}
    >
      {icon}
      <span>{status.replace(/_/g, ' ')}</span>
    </span>
  )
}

export function ErrorBanner({
  title = 'Something went wrong',
  message,
  onRetry,
}: {
  title?: string
  message: string
  onRetry?: () => void
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" aria-hidden="true" />
        <div>
          <p className="font-medium text-rose-100">{title}</p>
          <p className="mt-0.5 text-xs text-rose-200/90">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-lg border border-rose-400/40 bg-rose-500/20 px-3 py-1.5 text-xs font-medium text-rose-100 hover:bg-rose-500/30 focus:outline-2 focus:outline-rose-400"
        >
          Retry
        </button>
      )}
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode
  title: string
  description: string
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[var(--v2a-border)] bg-[var(--v2a-surface)] p-10 text-center">
      {icon && <div className="mb-3 text-[var(--v2a-muted)]">{icon}</div>}
      <h3 className="text-sm font-semibold text-[var(--v2a-text)]">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-[var(--v2a-muted)]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function SkeletonCard() {
  return (
    <div className="animate-pulse rounded-xl border border-[var(--v2a-border)] bg-[var(--v2a-surface)] p-5">
      <div className="h-4 w-1/3 rounded bg-[var(--v2a-elevated)]" />
      <div className="mt-3 h-3 w-2/3 rounded bg-[var(--v2a-elevated)]" />
      <div className="mt-4 h-8 w-1/4 rounded bg-[var(--v2a-elevated)]" />
    </div>
  )
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = 'Confirm',
  danger = false,
  isPending = false,
  onConfirm,
  onCancel,
}: {
  open: boolean
  title: string
  description: string
  confirmLabel?: string
  danger?: boolean
  isPending?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  if (!open) return null
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
    >
      <div className="w-full max-w-md rounded-xl border border-[var(--v2a-border)] bg-[var(--v2a-surface)] p-6 shadow-2xl">
        <h2
          id="confirm-dialog-title"
          className="text-base font-semibold text-[var(--v2a-text)]"
        >
          {title}
        </h2>
        <p className="mt-2 text-xs leading-relaxed text-[var(--v2a-muted)]">
          {description}
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={isPending}
            className="rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3.5 py-2 text-xs font-medium text-[var(--v2a-text)] hover:opacity-90"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isPending}
            className={`rounded-lg px-3.5 py-2 text-xs font-medium text-white disabled:opacity-50 ${
              danger
                ? 'bg-rose-600 hover:bg-rose-700'
                : 'bg-indigo-600 hover:bg-indigo-700'
            }`}
          >
            {isPending ? 'Processing...' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
