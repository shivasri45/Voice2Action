"""Top-level v1 API router."""

from fastapi import APIRouter

from app.api.v1 import (
    ai,
    compiler,
    health,
    innovations,
    integrations,
    runs,
    schedules,
    tools,
    workflows,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(workflows.router)
api_router.include_router(runs.router)
api_router.include_router(schedules.router)
api_router.include_router(innovations.router)
api_router.include_router(ai.router)
api_router.include_router(compiler.router)
api_router.include_router(integrations.router)
api_router.include_router(tools.router)
