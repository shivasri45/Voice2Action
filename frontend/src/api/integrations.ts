import type {
  IntegrationStatusItem,
  ToolConfirmResponse,
  ToolResult,
} from '../types/integrations'
import { apiRequest } from './client'

export async function listIntegrations(): Promise<IntegrationStatusItem[]> {
  const data = await apiRequest<{ integrations: IntegrationStatusItem[] }>(
    '/api/v1/integrations',
  )
  return data.integrations
}

export function testIntegration(
  integrationId: IntegrationStatusItem['id'],
): Promise<IntegrationStatusItem> {
  return apiRequest<IntegrationStatusItem>(
    `/api/v1/integrations/${integrationId}/test`,
    { method: 'POST' },
  )
}

export function confirmToolTest(
  toolId: string,
  params: Record<string, unknown>,
): Promise<ToolConfirmResponse> {
  return apiRequest<ToolConfirmResponse>(`/api/v1/tools/${toolId}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ params }),
  })
}

export function testTool(
  toolId: string,
  params: Record<string, unknown>,
  confirmationToken?: string,
): Promise<ToolResult> {
  return apiRequest<ToolResult>(`/api/v1/tools/${toolId}/test`, {
    method: 'POST',
    body: JSON.stringify({
      params,
      confirmation_token: confirmationToken ?? null,
    }),
  })
}
