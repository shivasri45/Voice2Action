import { useState } from 'react'
import { compareWorkflowScenarios, simulateWorkflow } from '../api/innovations'
import type { ScenarioCompareResponse, SimulationReport } from '../types/innovations'
import type { WorkflowDetail } from '../types/runs'

export function WorkflowSimulatorPanel({ detail }: { detail: WorkflowDetail }) {
  const firstActionNode = detail.current_definition?.nodes.find(
    (n) => n.type === 'action',
  )
  const [targetNodeId, setTargetNodeId] = useState<string>(
    firstActionNode?.id ?? 'fetch_issues',
  )
  const [mockCountA, setMockCountA] = useState<number>(3)
  const [mockCountB, setMockCountB] = useState<number>(15)
  const [isRunning, setIsRunning] = useState(false)
  const [singleReport, setSingleReport] = useState<SimulationReport | null>(null)
  const [comparison, setComparison] = useState<ScenarioCompareResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  const buildIssueOverride = (count: number): Record<string, Record<string, unknown>> => ({
    [targetNodeId]: {
      repository: 'example/repo',
      count,
      issues: [],
      truncated: false,
    },
  })

  const handleSimulateSingle = async () => {
    setIsRunning(true)
    setError(null)
    setComparison(null)
    try {
      const res = await simulateWorkflow(detail.id, {
        workflow_version_id: detail.current_version_id ?? undefined,
        scenario_name: `Single Scenario (count=${mockCountA})`,
        node_outputs: buildIssueOverride(mockCountA),
      })
      setSingleReport(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Simulation failed.')
    } finally {
      setIsRunning(false)
    }
  }

  const handleCompareScenarios = async () => {
    setIsRunning(true)
    setError(null)
    setSingleReport(null)
    try {
      const res = await compareWorkflowScenarios(detail.id, {
        workflow_version_id: detail.current_version_id ?? undefined,
        scenarios: [
          {
            name: `Scenario A (${mockCountA} issues)`,
            node_outputs: buildIssueOverride(mockCountA),
          },
          {
            name: `Scenario B (${mockCountB} issues)`,
            node_outputs: buildIssueOverride(mockCountB),
          },
        ],
      })
      setComparison(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Scenario comparison failed.')
    } finally {
      setIsRunning(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="rounded-lg border-2 border-indigo-300 bg-indigo-50 px-4 py-2 text-xs font-semibold text-indigo-900">
        SIMULATION — No external actions are performed.
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-4">
        <div className="grid gap-3 sm:grid-cols-3 text-xs">
          <div>
            <label className="block font-medium text-slate-700 mb-1">
              Override Node ID
            </label>
            <input
              type="text"
              value={targetNodeId}
              onChange={(e) => setTargetNodeId(e.target.value)}
              className="w-full rounded border border-slate-300 px-2 py-1.5"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">
              Scenario A Issue Count
            </label>
            <input
              type="number"
              min={0}
              value={mockCountA}
              onChange={(e) => setMockCountA(Number(e.target.value))}
              className="w-full rounded border border-slate-300 px-2 py-1.5"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700 mb-1">
              Scenario B Issue Count
            </label>
            <input
              type="number"
              min={0}
              value={mockCountB}
              onChange={(e) => setMockCountB(Number(e.target.value))}
              className="w-full rounded border border-slate-300 px-2 py-1.5"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void handleSimulateSingle()}
            disabled={isRunning}
            className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:bg-slate-300"
          >
            Simulate Scenario A
          </button>
          <button
            type="button"
            onClick={() => void handleCompareScenarios()}
            disabled={isRunning}
            className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:bg-slate-300"
          >
            Compare What-If Scenarios (A vs B)
          </button>
        </div>

        {error && (
          <div className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
            {error}
          </div>
        )}

        {singleReport && (
          <div className="border-t border-slate-200 pt-3 space-y-2 text-xs">
            <div className="font-semibold text-slate-900">
              {singleReport.scenario_name} — Outcome: {singleReport.overall_outcome}
            </div>
            <div>
              <strong>Would Execute:</strong>{' '}
              {singleReport.executed_nodes.join(', ') || 'None'}
            </div>
            <div>
              <strong>Would Skip:</strong>{' '}
              {singleReport.skipped_nodes.join(', ') || 'None'}
            </div>
            {singleReport.proposed_external_actions.length > 0 && (
              <div className="rounded border border-amber-200 bg-amber-50 p-2">
                <strong>Proposed External Actions (NOT sent):</strong>
                <pre className="mt-1 text-[11px] overflow-auto">
                  {JSON.stringify(singleReport.proposed_external_actions, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}

        {comparison && (
          <div className="grid gap-4 sm:grid-cols-2 border-t border-slate-200 pt-3">
            {comparison.results.map((rep, idx) => (
              <div
                key={idx}
                className="rounded border border-slate-200 bg-slate-50 p-3 text-xs space-y-1.5"
              >
                <div className="font-semibold text-slate-900">{rep.scenario_name}</div>
                <div>
                  <strong>Outcome:</strong> {rep.overall_outcome}
                </div>
                <div>
                  <strong>Would Execute:</strong>{' '}
                  {rep.executed_nodes.join(', ') || 'None'}
                </div>
                <div>
                  <strong>Would Skip:</strong>{' '}
                  {rep.skipped_nodes.join(', ') || 'None'}
                </div>
                <div>
                  <strong>Telegram Alert:</strong>{' '}
                  {rep.proposed_external_actions.length > 0
                    ? 'Would send (simulated only)'
                    : 'Would NOT send'}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
