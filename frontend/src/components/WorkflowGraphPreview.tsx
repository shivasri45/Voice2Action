import { Background, Controls, type Edge, type Node, ReactFlow } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useMemo } from 'react'
import type { WorkflowDefinition } from '../types/compiler'
import type { NodeDiffStatus } from '../types/innovations'
import type { StepRunStatus } from '../types/runs'

const DIFF_STYLE: Record<NodeDiffStatus, { background: string; border: string }> = {
  unchanged: { background: '#ffffff', border: '1px solid #cbd5e1' },
  added: { background: '#ecfdf5', border: '2px solid #10b981' },
  removed: { background: '#fef2f2', border: '2px solid #ef4444' },
  modified: { background: '#fffbeb', border: '2px solid #f59e0b' },
}

const STATUS_STYLE: Record<StepRunStatus, { background: string; border: string }> = {
  pending: { background: '#ffffff', border: '1px solid #cbd5e1' },
  running: { background: '#eff6ff', border: '2px solid #2563eb' },
  succeeded: { background: '#ecfdf5', border: '2px solid #10b981' },
  failed: { background: '#fef2f2', border: '2px solid #ef4444' },
  skipped: { background: '#f1f5f9', border: '1px dashed #94a3b8' },
  cancelled: { background: '#f8fafc', border: '1px solid #94a3b8' },
  indeterminate: { background: '#fffbeb', border: '2px solid #d97706' },
  interrupted: { background: '#fff7ed', border: '2px dashed #ea580c' },
}

function formatConditionOperand(operand: unknown): string {
  if (
    operand &&
    typeof operand === 'object' &&
    'node_id' in operand &&
    'path' in operand
  ) {
    const ref = operand as { node_id: string; path: string }
    return `${ref.node_id}.${ref.path}`
  }
  return JSON.stringify(operand)
}

function buildGraphElements(
  workflow: WorkflowDefinition,
  nodeStatuses?: Record<string, StepRunStatus>,
  diffStatuses?: Record<string, NodeDiffStatus>,
): {
  nodes: Node[]
  edges: Edge[]
} {
  const inDegree = new Map<string, number>()
  const children = new Map<string, string[]>()
  for (const node of workflow.nodes) {
    inDegree.set(node.id, 0)
    children.set(node.id, [])
  }
  for (const edge of workflow.edges) {
    inDegree.set(edge.target, (inDegree.get(edge.target) ?? 0) + 1)
    children.get(edge.source)?.push(edge.target)
  }

  // Deterministic BFS level assignment starting at level 1 (level 0 is Trigger)
  const levelMap = new Map<string, number>()
  const queue: string[] = []
  for (const node of workflow.nodes) {
    if ((inDegree.get(node.id) ?? 0) === 0) {
      levelMap.set(node.id, 1)
      queue.push(node.id)
    }
  }
  while (queue.length > 0) {
    const curr = queue.shift()!
    const currLevel = levelMap.get(curr) ?? 1
    for (const next of children.get(curr) ?? []) {
      const prevLevel = levelMap.get(next) ?? 0
      if (currLevel + 1 > prevLevel) {
        levelMap.set(next, currLevel + 1)
        queue.push(next)
      }
    }
  }

  const levelGroups = new Map<number, string[]>()
  for (const node of workflow.nodes) {
    const lvl = levelMap.get(node.id) ?? 1
    const group = levelGroups.get(lvl) ?? []
    group.push(node.id)
    levelGroups.set(lvl, group)
  }

  const triggerLabel =
    workflow.trigger.type === 'schedule'
      ? `Schedule: ${workflow.trigger.cron ?? ''} (${workflow.trigger.timezone ?? 'UTC'})`
      : 'Manual Trigger'

  const rfNodes: Node[] = [
    {
      id: '__trigger__',
      position: { x: 40, y: 80 },
      data: { label: triggerLabel },
      style: {
        background: '#eef2ff',
        border: '1px solid #6366f1',
        borderRadius: 8,
        padding: 10,
        fontSize: 12,
        width: 210,
      },
    },
  ]

  const rfEdges: Edge[] = []
  for (const node of workflow.nodes) {
    if ((inDegree.get(node.id) ?? 0) === 0) {
      rfEdges.push({
        id: `trigger-${node.id}`,
        source: '__trigger__',
        target: node.id,
        animated: false,
      })
    }
  }

  for (const node of workflow.nodes) {
    const lvl = levelMap.get(node.id) ?? 1
    const group = levelGroups.get(lvl) ?? [node.id]
    const rowIndex = group.indexOf(node.id)

    let label = node.id
    if (node.type === 'action') {
      label = `${node.name || node.id}\n[${node.tool ?? 'action'}]`
    } else if (node.condition) {
      const left = formatConditionOperand(node.condition.left)
      const right =
        node.condition.right !== undefined
          ? ` ${formatConditionOperand(node.condition.right)}`
          : ''
      label = `Condition: ${node.id}\n${left} ${node.condition.operator}${right}`
    }

    const status = nodeStatuses?.[node.id]
    const diffStatus = diffStatuses?.[node.id]
    const defaultStyle = {
      background: node.type === 'condition' ? '#fffbeb' : '#ffffff',
      border: node.type === 'condition' ? '1px solid #f59e0b' : '1px solid #cbd5e1',
    }
    const resolvedStyle = status
      ? STATUS_STYLE[status]
      : diffStatus
        ? DIFF_STYLE[diffStatus]
        : defaultStyle

    const badgeText = status
      ? `[${status.toUpperCase()}]`
      : diffStatus && diffStatus !== 'unchanged'
        ? `[${diffStatus.toUpperCase()}]`
        : null

    rfNodes.push({
      id: node.id,
      position: { x: 40 + lvl * 260, y: 40 + rowIndex * 120 },
      data: { label: badgeText ? `${label}\n${badgeText}` : label },
      style: {
        background: resolvedStyle.background,
        border: resolvedStyle.border,
        borderRadius: 8,
        padding: 10,
        fontSize: 12,
        whiteSpace: 'pre-line',
        width: 210,
      },
    })
  }

  for (const [idx, edge] of workflow.edges.entries()) {
    rfEdges.push({
      id: `e-${idx}-${edge.source}-${edge.target}`,
      source: edge.source,
      target: edge.target,
      label: edge.branch ?? undefined,
      style:
        edge.branch === 'true'
          ? { stroke: '#10b981' }
          : edge.branch === 'false'
            ? { stroke: '#ef4444' }
            : undefined,
    })
  }

  return { nodes: rfNodes, edges: rfEdges }
}

export function WorkflowGraphPreview({
  workflow,
  nodeStatuses,
  diffStatuses,
}: {
  workflow: WorkflowDefinition
  nodeStatuses?: Record<string, StepRunStatus>
  diffStatuses?: Record<string, NodeDiffStatus>
}) {
  const { nodes, edges } = useMemo(
    () => buildGraphElements(workflow, nodeStatuses, diffStatuses),
    [workflow, nodeStatuses, diffStatuses],
  )

  if (workflow.nodes.length === 0) {
    return (
      <div className="rounded-md border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">
        No nodes to display in workflow graph.
      </div>
    )
  }

  return (
    <div className="h-72 w-full rounded-lg border border-slate-200 bg-slate-50">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        fitView
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
      >
        <Background />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  )
}
