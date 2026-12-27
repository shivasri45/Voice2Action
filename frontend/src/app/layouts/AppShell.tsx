import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  History,
  LayoutDashboard,
  Menu,
  Mic,
  Moon,
  Plug,
  Settings as SettingsIcon,
  Sun,
  Workflow,
  X,
} from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { fetchHealth, fetchReadiness } from '../../api/workflows'
import { usePreferences } from '../providers'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/create', label: 'Create Automation', icon: Mic, end: false },
  { to: '/workflows', label: 'My Workflows', icon: Workflow, end: false },
  { to: '/history', label: 'Execution History', icon: History, end: false },
  { to: '/integrations', label: 'Integrations', icon: Plug, end: false },
  { to: '/settings', label: 'Settings', icon: SettingsIcon, end: false },
]

function resolvePageTitle(pathname: string): string {
  if (pathname === '/') return 'Dashboard'
  if (pathname.startsWith('/create')) return 'Create Automation'
  if (pathname.startsWith('/workflows/') && pathname.includes('/runs/')) {
    return 'Execution Monitor'
  }
  if (pathname.startsWith('/workflows/')) return 'Workflow Studio'
  if (pathname.startsWith('/workflows')) return 'My Workflows'
  if (pathname.startsWith('/history')) return 'Execution History'
  if (pathname.startsWith('/integrations')) return 'Integrations & Tool Lab'
  if (pathname.startsWith('/settings')) return 'Settings'
  return 'Voice2Action'
}

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const { pathname } = useLocation()
  const { preferences, updatePreferences } = usePreferences()

  const healthQuery = useQuery({
    queryKey: ['system-health'],
    queryFn: async () => {
      const [health, ready] = await Promise.all([
        fetchHealth(),
        fetchReadiness().catch(() => null),
      ])
      return { health, ready }
    },
    refetchInterval: 30_000,
  })

  const pageTitle = resolvePageTitle(pathname)
  const isConnected = healthQuery.data?.ready?.status === 'ready'
  const isDegraded = Boolean(healthQuery.data && !isConnected)

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div className="space-y-6">
        <Link
          to="/"
          onClick={() => setMobileOpen(false)}
          className="flex items-center gap-2.5 px-2 py-1"
        >
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Activity className="h-4 w-4" aria-hidden="true" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-[var(--v2a-text)]">
              Voice2Action
            </div>
            <div className="text-[11px] text-[var(--v2a-muted)]">
              Automation Studio
            </div>
          </div>
        </Link>

        <nav aria-label="Primary navigation" className="space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-lg px-3 py-2 text-xs font-medium transition ${
                    isActive
                      ? 'bg-indigo-600/15 text-indigo-400 border border-indigo-500/30'
                      : 'text-[var(--v2a-muted)] hover:bg-[var(--v2a-elevated)] hover:text-[var(--v2a-text)] border border-transparent'
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            )
          })}
        </nav>
      </div>

      <div className="rounded-xl border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] p-3 text-[11px] text-[var(--v2a-muted)]">
        <div className="font-medium text-[var(--v2a-text)]">Single-User Prototype</div>
        <p className="mt-1 leading-relaxed">
          Voice commands are processed via Sarvam AI. External writes require explicit approval.
        </p>
      </div>
    </div>
  )

  return (
    <div className="flex min-h-screen bg-[var(--v2a-bg)] text-[var(--v2a-text)]">
      {/* Desktop Sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-[var(--v2a-border)] bg-[var(--v2a-surface)] lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-64 border-r border-[var(--v2a-border)] bg-[var(--v2a-surface)]">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation menu"
              className="absolute right-3 top-4 rounded-lg p-1.5 text-[var(--v2a-muted)] hover:text-[var(--v2a-text)]"
            >
              <X className="h-4 w-4" />
            </button>
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-4 border-b border-[var(--v2a-border)] bg-[var(--v2a-surface)]/95 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-lg border border-[var(--v2a-border)] p-1.5 text-[var(--v2a-muted)] hover:text-[var(--v2a-text)] lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <h1 className="text-sm font-semibold text-[var(--v2a-text)] sm:text-base">
              {pageTitle}
            </h1>
          </div>

          <div className="flex items-center gap-2.5">
            <span
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                healthQuery.isLoading
                  ? 'border-[var(--v2a-border)] text-[var(--v2a-muted)]'
                  : isConnected
                    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                    : isDegraded
                      ? 'border-amber-500/30 bg-amber-500/10 text-amber-400'
                      : 'border-rose-500/30 bg-rose-500/10 text-rose-400'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isConnected
                    ? 'bg-emerald-400'
                    : isDegraded
                      ? 'bg-amber-400'
                      : 'bg-rose-400'
                }`}
                aria-hidden="true"
              />
              {healthQuery.isLoading
                ? 'Checking API...'
                : isConnected
                  ? 'Backend Connected'
                  : isDegraded
                    ? 'DB Degraded'
                    : 'Backend Offline'}
            </span>

            <button
              type="button"
              onClick={() =>
                updatePreferences({
                  theme: preferences.theme === 'dark' ? 'light' : 'dark',
                })
              }
              aria-label={`Switch to ${preferences.theme === 'dark' ? 'light' : 'dark'} theme`}
              className="rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] p-2 text-[var(--v2a-muted)] hover:text-[var(--v2a-text)]"
            >
              {preferences.theme === 'dark' ? (
                <Sun className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Moon className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </button>

            <Link
              to="/create"
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white shadow-xs hover:bg-indigo-700 focus:outline-2 focus:outline-indigo-400"
            >
              <Mic className="h-3.5 w-3.5" aria-hidden="true" />
              <span>+ Create with Voice</span>
            </Link>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
