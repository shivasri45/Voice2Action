import { Navigate, createBrowserRouter } from 'react-router-dom'
import { CreateAutomationPage } from '../features/create/CreateAutomationPage'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { ExecutionHistoryPage } from '../features/executions/ExecutionHistoryPage'
import { IntegrationsPage } from '../features/integrations/IntegrationsPage'
import { SettingsPage } from '../features/settings/SettingsPage'
import { WorkflowStudioPage } from '../features/studio/WorkflowStudioPage'
import { WorkflowsPage } from '../features/workflows/WorkflowsPage'
import { AppShell } from './layouts/AppShell'

export const appRouter = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: 'create', element: <CreateAutomationPage /> },
      { path: 'workflows', element: <WorkflowsPage /> },
      { path: 'workflows/:workflowId', element: <WorkflowStudioPage /> },
      { path: 'history', element: <ExecutionHistoryPage /> },
      { path: 'integrations', element: <IntegrationsPage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
])
