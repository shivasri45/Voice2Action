import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AppProviders } from '../app/providers'
import { AppShell } from '../app/layouts/AppShell'
import { WorkflowSimulatorPanel } from '../components/WorkflowSimulatorPanel'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { SettingsPage } from '../features/settings/SettingsPage'
import type { WorkflowDetail } from '../types/runs'

function renderWithProviders(ui: React.ReactElement, initialRoute = '/') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={qc}>
      <AppProviders>
        <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
      </AppProviders>
    </QueryClientProvider>,
  )
}

describe('Voice2Action Phase 8 Frontend', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    window.localStorage.clear()
  })

  it('renders AppShell navigation, Dashboard metrics, and example command click', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith('/api/v1/health')) {
          return new Response(
            JSON.stringify({ status: 'ok', service: 'api', environment: 'test' }),
            { status: 200 },
          )
        }
        if (url.endsWith('/api/v1/ready')) {
          return new Response(
            JSON.stringify({ status: 'ready', database: 'connected' }),
            { status: 200 },
          )
        }
        if (url.includes('/api/v1/workflows')) {
          return new Response(
            JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }),
            { status: 200 },
          )
        }
        if (url.includes('/api/v1/schedules')) {
          return new Response(JSON.stringify({ items: [], total: 0 }), {
            status: 200,
          })
        }
        if (url.includes('/api/v1/runs')) {
          return new Response(
            JSON.stringify({ items: [], total: 0, limit: 8, offset: 0 }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({}), { status: 200 })
      }),
    )

    renderWithProviders(
      <Routes>
        <Route path="/" element={<AppShell />}>
          <Route index element={<DashboardPage />} />
        </Route>
      </Routes>,
    )

    expect(await screen.findByText('Voice Command Studio')).toBeInTheDocument()
    expect(await screen.findByText('Backend Connected')).toBeInTheDocument()

    const exampleBtn = screen.getByText(/Roz shaam 6 baje/i)
    fireEvent.click(exampleBtn)
    const textarea = screen.getByLabelText('Workflow voice or text command') as HTMLTextAreaElement
    expect(textarea.value).toContain('Roz shaam 6 baje')
  })

  it('persists non-sensitive preferences on SettingsPage', async () => {
    renderWithProviders(<SettingsPage />, '/settings')
    const select = screen.getByLabelText('Preferred Interaction Language')
    fireEvent.change(select, { target: { value: 'hi-IN' } })
    await waitFor(() => {
      const stored = window.localStorage.getItem('v2a_user_preferences_v1')
      expect(stored).toContain('hi-IN')
    })
  })

  it('renders WorkflowSimulatorPanel with persistent SIMULATION banner and runs scenario compare', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            mode: 'offline_simulation',
            banner: 'SIMULATION — No external actions are performed.',
            workflow_id: 'wf-1',
            workflow_version_id: 'v-1',
            results: [
              {
                mode: 'offline_simulation',
                banner: 'SIMULATION — No external actions are performed.',
                workflow_id: 'wf-1',
                workflow_version_id: 'v-1',
                scenario_name: 'Scenario A (3 issues)',
                overall_outcome: 'would_succeed',
                executed_nodes: ['fetch_issues', 'check_count'],
                skipped_nodes: ['notify'],
                proposed_external_actions: [],
                required_permissions: [],
                warnings: [],
                trace: [],
              },
              {
                mode: 'offline_simulation',
                banner: 'SIMULATION — No external actions are performed.',
                workflow_id: 'wf-1',
                workflow_version_id: 'v-1',
                scenario_name: 'Scenario B (15 issues)',
                overall_outcome: 'would_succeed',
                executed_nodes: ['fetch_issues', 'check_count', 'notify'],
                skipped_nodes: [],
                proposed_external_actions: [{ executed: false }],
                required_permissions: [],
                warnings: [],
                trace: [],
              },
            ],
          }),
          { status: 200 },
        ),
      ),
    )

    const detail: WorkflowDetail = {
      id: 'wf-1',
      name: 'GitHub Monitor',
      description: null,
      status: 'draft',
      current_version_id: 'v-1',
      current_version_number: 1,
      created_at: '2026-12-27T00:00:00Z',
      updated_at: '2026-12-27T00:00:00Z',
      current_definition: {
        schema_version: '1.0',
        version: 1,
        name: 'GitHub Monitor',
        trigger: { type: 'manual' },
        nodes: [
          {
            id: 'fetch_issues',
            type: 'action',
            tool: 'github.list_open_issues',
            params: { owner: 'octocat', repository: 'hello-world' },
          },
        ],
        edges: [],
      },
    }

    renderWithProviders(<WorkflowSimulatorPanel detail={detail} />)
    expect(
      screen.getByText('SIMULATION — No external actions are performed.'),
    ).toBeInTheDocument()

    fireEvent.click(screen.getByText('Compare What-If Scenarios (A vs B)'))
    expect(await screen.findByText('Scenario A (3 issues)')).toBeInTheDocument()
    expect(screen.getByText('Would send (simulated only)')).toBeInTheDocument()
    expect(screen.getByText('Would NOT send')).toBeInTheDocument()
  })
})
