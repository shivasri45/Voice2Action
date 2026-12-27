# Voice2Action — UI Design System (Phase 8)

## Theme & Color Tokens (`frontend/src/index.css`)

Dark-first palette with optional light-theme toggle (`html.light`):

| Token | Dark Value | Light Value | Usage |
| :--- | :--- | :--- | :--- |
| `--v2a-bg` | `#090d16` | `#f8fafc` | Page canvas |
| `--v2a-surface` | `#111827` | `#ffffff` | Cards, sidebar, header |
| `--v2a-elevated` | `#182231` | `#f1f5f9` | Inputs, table headers |
| `--v2a-border` | `#263244` | `#e2e8f0` | Hairline borders |
| `--v2a-primary` | `#6366f1` | `#4f46e5` | Primary actions |
| `--v2a-accent` | `#38bdf8` | `#0284c7` | Active/running indicators |
| `--v2a-success` | `#22c55e` | `#16a34a` | Succeeded/connected |
| `--v2a-warning` | `#f59e0b` | `#d97706` | Indeterminate/unverified |
| `--v2a-danger` | `#ef4444` | `#dc2626` | Failed/destructive |

## Accessibility

- Semantic landmarks (`<aside>`, `<header>`, `<main>`, `<nav>`), ARIA labels on icon buttons and filters, `role="alert"` on error banners, `role="dialog"` on confirmation modals.
- `prefers-reduced-motion` and explicit `html.reduced-motion` toggle supported.
- All voice controls include full text-input alternatives.
