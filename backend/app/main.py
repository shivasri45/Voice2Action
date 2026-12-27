"""FastAPI application factory and lifecycle configuration."""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint

from app.api.v1.router import api_router
from app.compiler.patch_compiler import PatchProposalStore
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, correlation_id_ctx, get_logger
from app.core.security import SlidingWindowRateLimiter, is_billable_ai_path, tokens_match
from app.db.session import DefaultSessionLocal, create_db_engine, create_session_factory
from app.engine.runtime import LocalExecutionManager
from app.integrations.github.client import GitHubClient
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.telegram.client import TelegramClient
from app.scheduler.manager import SchedulerManager
from app.services.integration_service import IntegrationService
from app.tools.builtin import build_tool_registry

logger = get_logger(__name__)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncGenerator[None, None]:
        logger.info(
            "Starting Voice2Action API",
            extra={"extra_data": {"environment": settings.app_env}},
        )
        sarvam_client = SarvamHttpClient(settings)
        github_client = GitHubClient(settings)
        telegram_client = TelegramClient(settings)

        app_instance.state.sarvam_http_client = sarvam_client
        app_instance.state.github_client = github_client
        app_instance.state.telegram_client = telegram_client
        app_instance.state.tool_registry = build_tool_registry(
            settings=settings,
            sarvam_http_client=sarvam_client,
            github_client=github_client,
            telegram_client=telegram_client,
        )
        app_instance.state.integration_service = IntegrationService(
            settings=settings,
            github_client=github_client,
            telegram_client=telegram_client,
            sarvam_http_client=sarvam_client,
        )
        override_engine = (
            create_db_engine(settings.database_url) if settings_override is not None else None
        )
        session_factory = (
            create_session_factory(override_engine)
            if override_engine is not None
            else DefaultSessionLocal
        )
        execution_manager = LocalExecutionManager(
            session_factory=session_factory,
            registry=app_instance.state.tool_registry,
            settings=settings,
        )
        scheduler_manager = SchedulerManager(
            session_factory=session_factory,
            execution_manager=execution_manager,
            registry=app_instance.state.tool_registry,
            settings=settings,
            verified_integrations=app_instance.state.integration_service.verified_map(),
        )
        scheduler_manager.startup()
        app_instance.state.session_factory = session_factory
        app_instance.state.execution_manager = execution_manager
        app_instance.state.scheduler_manager = scheduler_manager
        app_instance.state.patch_proposal_store = PatchProposalStore()
        try:
            yield
        finally:
            scheduler_manager.shutdown()
            await execution_manager.shutdown()
            await sarvam_client.aclose()
            await github_client.aclose()
            await telegram_client.aclose()
            if override_engine is not None:
                override_engine.dispose()
            logger.info("Shutting down Voice2Action API")

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Correlation-ID"],
    )

    rate_limiter = SlidingWindowRateLimiter(settings.ai_rate_limit_per_minute)

    @application.middleware("http")
    async def security_and_rate_limit_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path
        if request.method != "OPTIONS" and path.startswith(settings.api_v1_prefix):
            if settings.demo_access_token is not None and path not in {
                f"{settings.api_v1_prefix}/health",
                f"{settings.api_v1_prefix}/ready",
            }:
                auth_header = request.headers.get("Authorization", "")
                bearer = (
                    auth_header.removeprefix("Bearer ").strip()
                    if auth_header.startswith("Bearer ")
                    else None
                )
                provided = request.headers.get("X-Demo-Token") or bearer
                expected = settings.demo_access_token.get_secret_value()
                if not tokens_match(expected, provided):
                    return JSONResponse(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        content={
                            "error": {
                                "code": "unauthorized",
                                "message": "Valid demo access token is required.",
                                "details": None,
                                "correlation_id": correlation_id_ctx.get(),
                            }
                        },
                    )

            if is_billable_ai_path(path):
                client_ip = request.client.host if request.client else "unknown"
                if not rate_limiter.allow(client_ip):
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={
                            "error": {
                                "code": "rate_limited",
                                "message": (
                                    "AI request rate limit exceeded. Please wait a minute."
                                ),
                                "details": None,
                                "correlation_id": correlation_id_ctx.get(),
                            }
                        },
                    )

        return await call_next(request)

    @application.middleware("http")
    async def correlation_id_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = correlation_id_ctx.set(correlation_id)
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = correlation_id
            return response
        finally:
            correlation_id_ctx.reset(token)

    register_exception_handlers(application)
    application.include_router(api_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
