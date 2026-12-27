import { IntegrationsDashboard } from '../../components/IntegrationsDashboard'
import { Card } from '../../components/ui/Primitives'

export function IntegrationsPage() {
  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold">Integrations &amp; Tool Lab</h2>
        <p className="text-xs text-[var(--v2a-muted)]">
          Verify backend provider connectivity (GitHub, Telegram, Sarvam AI, Built-in Utilities) and test registered tools.
        </p>
      </div>
      <Card className="p-5 bg-white text-slate-900">
        <IntegrationsDashboard />
      </Card>
    </div>
  )
}
