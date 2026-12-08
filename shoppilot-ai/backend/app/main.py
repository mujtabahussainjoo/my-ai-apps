"""ShopPilot AI Platform backend — FastAPI application entrypoint."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core import logging as core_logging
from app.core.config import Environment, Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.middleware import (
    CorrelationIdMiddleware,
    RateLimitMiddleware,
    RequestLoggingMiddleware,
)

app_version = "0.1.0"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application startup/shutdown hooks."""
    core_logging.configure_logging()
    log = structlog.get_logger(__name__)
    try:
        yield
    finally:
        log.info("application.shutdown")


def create_app(settings: Settings) -> FastAPI:
    """Application factory: builds the FastAPI app from injected settings."""
    application = FastAPI(
        title=settings.app_name,
        version=app_version,
        description=(
            "Enterprise AI E-Commerce Assistant Platform. "
            "Multi-tenant, multi-agent commerce assistant for Magento and other "
            "e-commerce storefronts."
        ),
        docs_url="/api/docs" if not settings.is_production else None,
        redoc_url="/api/redoc" if not settings.is_production else None,
        openapi_url="/api/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
        dependencies=[Depends(get_settings)],
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Correlation-ID", "X-CSRF-Token"],
        expose_headers=["X-Correlation-ID"],
    )

    application.add_middleware(CorrelationIdMiddleware)
    application.add_middleware(RequestLoggingMiddleware)
    application.add_middleware(RateLimitMiddleware, settings=settings)

    _register_routes(application, settings)
    register_exception_handlers(application)
    _register_routers(application)
    return application


def _register_routers(application: FastAPI) -> None:
    """Register v1 REST routers and the GraphQL router."""
    from app.api.graphql.schema import graphql_router
    from app.api.rest.v1.routers import (
        agents,
        ai,
        analytics,
        auth,
        chat,
        chatbot_bridge,
        conversations,
        evaluations,
        finetuning,
        guardrails,
        knowledge_base,
        logs,
        metrics,
        observability,
        prompts,
        stores,
        tenants,
        tools,
        users,
        widget,
    )

    application.include_router(auth.router, prefix="/api/v1")
    application.include_router(tenants.router, prefix="/api/v1")
    application.include_router(users.router, prefix="/api/v1")
    application.include_router(tools.router, prefix="/api/v1")
    application.include_router(stores.router, prefix="/api/v1")
    application.include_router(ai.router, prefix="/api/v1")
    application.include_router(chat.router, prefix="/api/v1")
    application.include_router(conversations.router, prefix="/api/v1")
    application.include_router(knowledge_base.router, prefix="/api/v1")
    application.include_router(agents.router, prefix="/api/v1")
    application.include_router(analytics.router, prefix="/api/v1")
    application.include_router(guardrails.router, prefix="/api/v1")
    application.include_router(logs.router, prefix="/api/v1")
    application.include_router(evaluations.router, prefix="/api/v1")
    application.include_router(finetuning.router, prefix="/api/v1")
    application.include_router(observability.router, prefix="/api/v1")
    application.include_router(chatbot_bridge.router, prefix="/api/v1")
    application.include_router(prompts.router, prefix="/api/v1")
    application.include_router(widget.router, prefix="/api/v1")
    application.include_router(metrics.router, prefix="/api")
    application.include_router(graphql_router)


def _register_routes(application: FastAPI, settings: Settings) -> None:
    """Register infrastructure + API routes."""

    @application.get("/api/health", tags=["Health"])
    async def health() -> dict[str, str]:
        """Liveness probe: process is up."""
        return {"status": "healthy", "version": app_version}

    @application.get("/api/health/ready", tags=["Health"])
    async def health_ready(request: Request) -> JSONResponse:
        """Readiness probe: dependencies (DB, Redis) reachable."""
        checks: dict[str, str] = {}
        status = "healthy"
        for dependency, check in _dependency_checks().items():
            ok, error = await check()
            checks[dependency] = "healthy" if ok else error
            if not ok:
                status = "unhealthy"
        return JSONResponse(
            status_code=200 if status == "healthy" else 503,
            content={"status": status, "checks": checks},
        )

    def _dependency_checks() -> dict[str, Any]:
        """Build the dependency health-check mapping."""
        from app.core.health import check_database, check_redis

        return {
            "database": check_database,
            "redis": check_redis,
        }

    if settings.app_env is not Environment.PRODUCTION:

        @application.get("/", include_in_schema=False)
        async def root() -> dict[str, str]:
            """Development landing route pointing to the API docs."""
            return {
                "name": settings.app_name,
                "docs": "/api/docs",
                "health": "/api/health",
            }


app = create_app(get_settings())
