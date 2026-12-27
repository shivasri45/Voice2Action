# Voice2Action — Frontend Architecture (Phase 8)

## Stack & Structure

- **Framework**: React 19 + TypeScript (strict) + Vite + Tailwind CSS v4 + `@xyflow/react` + `react-router-dom` + `@tanstack/react-query` + `lucide-react`.
- **Directory Layout (`frontend/src/`)**:
  - `app/`: `router.tsx`, `providers.tsx` (TanStack Query + local UI preferences), and `layouts/AppShell.tsx` (responsive collapsible sidebar + top bar with `+ Create with Voice` and live backend connectivity badge).
  - `components/ui/Primitives.tsx`: Reusable `Card`, `StatusBadge`, `ErrorBanner`, `EmptyState`, `SkeletonCard`, and accessible `ConfirmDialog`.
  - `features/`: Route-level feature pages (`dashboard/`, `create/`, `workflows/`, `studio/`, `executions/`, `integrations/`, `settings/`).
  - `api/` & `types/`: Typed REST clients and TypeScript contracts aligned with FastAPI OpenAPI schemas.

## Routes

- `/` — Dashboard (live backend counts, Voice Command Studio, workflows, recent runs)
- `/create` — Guided Voice-First Creation (`Capture → Understand → Compile → Review → Save`)
- `/workflows` — Searchable & filterable Workflow Management
- `/workflows/:workflowId` — Workflow Studio (DAG Graph, Approvals, Scheduling, AI Patching & Versions, What-If Simulator, Execution Evidence & Sarvam/Bulbul Explanations)
- `/history` — Filterable, paginated Execution History (`manual`/`scheduled` + `succeeded`/`failed`/`skipped`/`indeterminate`/`interrupted`)
- `/integrations` — Provider Status & Local Tool Lab
- `/settings` — Local UI Preferences (language, timezone, voice feedback, dark/light theme, reduced motion; zero secrets in `localStorage`)

## Testing

```powershell
cd frontend
npm test
npm run build
```
