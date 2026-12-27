# Voice2Action

**Speak your intent. Automate your work.**

Voice2Action is a multilingual (Hindi, English, Hinglish), voice-programmable workflow automation platform that compiles spoken instructions into validated, persistent, deterministic DAG workflows—with conversational patching, side-effect-free what-if simulation, and evidence-backed execution receipts.

## Architecture Overview

```mermaid
flowchart LR
  User["Browser UI (React + React Flow)"] --> Proxy["Caddy Reverse Proxy"]
  Proxy --> API["FastAPI Backend (uvicorn --workers 1)"]
  API --> DB[("PostgreSQL / SQLite")]
  API --> Sarvam["Sarvam AI (Saaras / 105B / Bulbul)"]
  API --> Engine["Deterministic DAG Engine + ToolRegistry"]
  Engine --> GitHub["GitHub REST API"]
  Engine --> Telegram["Telegram Bot API"]
  Scheduler["APScheduler 3.x"] --> Engine
```

## Core Innovations

1. **Voice-to-Workflow Compilation**: Converts Hindi, English, or Hinglish voice/text commands into strictly validated `WorkflowDefinition` DAGs with clarification rounds.
2. **Deterministic Execution Engine**: The LLM compiles once; a deterministic Python/NetworkX runtime executes sequentially with immutable versions, explicit approvals, idempotency keys, and cooperative cancellation.
3. **Conversational Workflow Patching**: Modify existing workflows in natural language with semantic diffs, active-schedule pause protection, and safe historical version rollback.
4. **Side-Effect-Free What-If Simulation**: Compare multiple scenarios offline without network calls, credentials, or external writes.
5. **Execution Evidence & Voice Explanations**: Downloadable JSON/Markdown execution receipts with canonical SHA-256 checksums and on-demand Sarvam Bulbul voice explanations.

## Sarvam AI Models Used

- **Speech-to-Text**: `saaras:v4` (`codemix` mode)
- **LLM**: `sarvam-105b` (structured JSON compilation, patching, summarization, explanations)
- **Text-to-Speech**: `bulbul:v3` (speaker `shubh`)

## Quick Start (Local Development)

### Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
Copy-Item .env.example .env
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend
```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

## Docker Deployment

```bash
docker compose config
docker compose build
docker compose up -d
```

See [Deployment Guide](docs/deployment.md) and [Operations Runbook](docs/operations.md) for PostgreSQL, Caddy HTTPS, `DEMO_ACCESS_TOKEN`, and backup/restore instructions.

## Testing & Verification

```powershell
# Backend
cd backend
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\ruff.exe format --check app tests
.\.venv\Scripts\pytest.exe -q
$env:PYTHONPATH="."; .\.venv\Scripts\python.exe evals/run_phase9_eval.py

# Frontend
cd frontend
npm test
npm run build
```

## Documentation

- [Architecture](docs/architecture.md) | [Frontend Architecture](docs/frontend-architecture.md) | [UI Design System](docs/ui-design-system.md)
- [Workflow Specification](docs/workflow-spec.md) | [Execution Engine](docs/execution-engine.md) | [Runtime State Machine](docs/runtime-state-machine.md)
- [Tool Registry](docs/tool-registry.md) | [Integrations](docs/integrations.md) | [Tool Security](docs/tool-security.md)
- [Scheduling & Recovery](docs/scheduling-and-recovery.md) | [Workflow Patching](docs/workflow-patching.md) | [Workflow Simulation](docs/workflow-simulation.md) | [Execution Evidence](docs/execution-evidence.md)
- [Deployment](docs/deployment.md) | [Operations](docs/operations.md) | [Hackathon Submission](docs/hackathon-submission.md) | [Judge Q&A](docs/judge-qa.md) | [Final Report](docs/final-report.md)
- [Implementation Status](docs/implementation-status.md)

## Security & Known Limitations

- Designed as a single-user, single-process (`--workers 1`) prototype; set `DEMO_ACCESS_TOKEN` before exposing publicly.
- Multi-user authentication/RBAC, distributed worker queues, and live Read-Only Preview simulation are out of scope for this MVP.
