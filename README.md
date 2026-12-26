# Voice2Action

Voice2Action is a multilingual, voice-programmable automation platform that converts natural-language instructions (Hindi, English, or Hinglish) into persistent, executable, and verifiable DAG workflows.

> **Current Status**: Phase 6 (Automated Scheduling, Persistence & Recovery) is implemented on top of Phases 1–5 as a single-user, single-process prototype. Authentication, multi-user tenancy, and distributed worker queues are future production requirements.

## Architecture Summary

- **Backend**: Modular monolith built with Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic, HTTPX, NetworkX, croniter, and SQLite (PostgreSQL-compatible).
- **AI & Compiler Layer**: Sarvam AI adapters (`saaras:v4`, `sarvam-105b`, `bulbul:v3`) + deterministic compiler & validator (`app/compiler/`).
- **Tool Registry & Integrations**: Authoritative `ToolRegistry` (`app/tools/`) with GitHub, Telegram, Sarvam summarize, and deterministic utility tools.
- **Execution Engine**: Deterministic sequential DAG runtime (`app/engine/`) with version approvals, preflight checks, idempotent manual runs, cooperative cancellation, and `WorkflowRun`/`StepRun` persistence.
- **Scheduler & Recovery**: Single-process APScheduler 3.x (`app/scheduler/`), atomic occurrence deduplication, lifecycle APIs (`activate`, `pause`, `resume`), and startup reconciliation.
- **Frontend**: React, Vite, TypeScript (strict mode), Tailwind CSS, and `@xyflow/react` (Workflows + Execution & Schedule Monitor, Compiler, Voice Lab, Integrations).
- **Documentation**:
  - [Architecture](docs/architecture.md)
  - [Workflow Specification](docs/workflow-spec.md)
  - [Sarvam AI Integration](docs/sarvam-integration.md)
  - [Compiler Architecture](docs/compiler.md)
  - [Tool Registry](docs/tool-registry.md)
  - [External Integrations](docs/integrations.md)
  - [Tool Security](docs/tool-security.md)
  - [Execution Engine](docs/execution-engine.md)
  - [Runtime State Machine](docs/runtime-state-machine.md)
  - [Scheduling & Recovery](docs/scheduling-and-recovery.md)
  - [Tool Catalog](docs/tool-catalog.md)
  - [Compiler Evaluation](docs/compiler-evaluation.md)
  - [Implementation Status](docs/implementation-status.md)

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm

## Backend Setup & Run

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -e ".[dev]"
```

Configure environment variables:

```powershell
Copy-Item .env.example .env
```

Run database migrations:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

Start the backend server:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

API docs are available at `http://127.0.0.1:8000/docs`.

## Backend Tests & Linting

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\ruff.exe format --check app tests
```

## Frontend Setup & Run

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Build for production:

```powershell
npm run build
```
