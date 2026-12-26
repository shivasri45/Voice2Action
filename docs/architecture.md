# Voice2Action — Architecture (Phase 1)

## Architectural Style

Voice2Action uses a **modular monolith** architecture in Phase 1. All backend domain modules live inside a single FastAPI application process backed by a relational database (SQLite for local development, PostgreSQL-compatible via SQLAlchemy 2.x and Alembic).

Microservices, Kubernetes, Redis, and Celery are intentionally excluded in Phase 1 to keep local development fast, testable, and hackathon-friendly while preserving clean module boundaries for Phase 2+.

## Backend Module Responsibilities

- `app/main.py`: FastAPI application factory (`create_app`), lifespan management, CORS middleware, correlation ID middleware, and router registration.
- `app/core/`:
  - `config.py`: Environment-based configuration via `pydantic-settings`.
  - `logging.py`: Structured JSON logging with `contextvars` correlation IDs and sensitive-key redaction.
  - `exceptions.py`: Domain exceptions (`AppError`, `NotFoundError`, `ConflictError`, `DomainValidationError`) and centralized HTTP exception handlers.
- `app/db/`:
  - `base.py`: SQLAlchemy `DeclarativeBase` with deterministic constraint naming conventions.
  - `session.py`: Engine factory (SQLite foreign key enforcement + PostgreSQL compatibility), session factory, `get_db` dependency, and connectivity check.
- `app/models/`: SQLAlchemy ORM models (`Workflow`, `WorkflowVersion`, `WorkflowRun`, `StepRun`) using UUID primary keys and timezone-aware UTC timestamps.
- `app/schemas/`:
  - `workflow_spec.py`: Versioned, provider-independent workflow specification (`WorkflowDefinition`) with discriminated unions and DAG structural validation.
  - `workflow_api.py`: Request/response DTOs for workflow CRUD, pagination, and immutable version listing.
  - `common.py`: Health, readiness, and standardized error envelope schemas.
- `app/repositories/`: Parameterized SQLAlchemy data access (`WorkflowRepository`).
- `app/services/`: Business logic and transaction boundaries (`WorkflowService`).
- `app/api/v1/`: Thin HTTP route handlers for `/api/v1/health`, `/api/v1/ready`, and `/api/v1/workflows`.
- `app/integrations/sarvam/`: Async HTTPX client, exceptions, schemas, and adapters for Sarvam Saaras STT, Sarvam V2 LLM, and Sarvam Bulbul TTS.
- `app/services/voice_service.py`: Coordinates `Audio -> STT -> LLM -> optional TTS` while keeping each capability independently callable.
- `app/api/v1/ai.py`: HTTP endpoints `/api/v1/ai/transcribe`, `/api/v1/ai/understand`, and `/api/v1/ai/synthesize`.
- `app/compiler/`: Declarative tool catalog, versioned Sarvam compiler prompts, NetworkX DAG validator, `croniter` schedule validator, output-reference validator, and `WorkflowCompiler` service.
- `app/api/v1/compiler.py`: HTTP endpoints `/api/v1/tools/catalog`, `/api/v1/compiler/compile`, and `/api/v1/compiler/validate`.
- `app/tools/`: Central `ToolRegistry`, `ToolExecutionContext`, `ConfirmationManager`, and built-in utility tools.
- `app/integrations/`: Provider adapters for `github/`, `telegram/`, and `sarvam/`.
- `app/services/integration_service.py`: Tracks integration status and non-destructive connection verification.
- `app/api/v1/integrations.py` & `tools.py`: Endpoints `/api/v1/integrations`, `/api/v1/integrations/{id}/test`, and gated local `/api/v1/tools/{id}/test`.
- `app/engine/`: Deterministic sequential DAG execution engine (`WorkflowExecutor`, `GraphRuntime`, `PreflightService`, `LocalExecutionManager`), state machines, reference resolver, and condition evaluator.
- `app/services/run_service.py` & `app/api/v1/runs.py`: Version approval, preflight, idempotent manual run creation, step inspection, and cooperative cancellation.
- **Phase 6+ Extension Packages** (reserved namespaces, not implemented yet):
  - `app/scheduler/`: Cron trigger management (APScheduler) and restart reconciliation.

## Frontend Architecture

- `frontend/src/api/`: Typed HTTP client (`client.ts`) using `VITE_API_BASE_URL` and endpoint helpers (`workflows.ts`).
- `frontend/src/types/`: Strict TypeScript interfaces matching backend v1 API contracts.
- `frontend/src/App.tsx`: Minimal layout, navigation shell, backend health/readiness indicator, and workflow listing with loading, error, and empty states.

## Key Architectural Decisions

1. **Immutable Workflow Versions**: Executable workflow definitions are stored as immutable snapshots in `workflow_versions`. Metadata-only updates (`name`, `description`) update `workflows` without creating redundant versions.
2. **Soft Archive over Hard Delete**: `DELETE /api/v1/workflows/{id}` transitions `status` to `archived` to preserve version and future run audit trails.
3. **Single-User Local Prototype**: Authentication and multi-tenancy are deferred; Phase 1 assumes a trusted local environment and is not production-ready without auth.
