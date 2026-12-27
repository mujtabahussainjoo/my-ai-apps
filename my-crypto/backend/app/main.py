import time
import uuid
from contextvars import ContextVar

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import configure_logging

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

configure_logging(settings.log_level, pretty=(settings.app_env == "dev"))


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        token = request_id_ctx.set(rid)
        start = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            import logging

            logging.getLogger("app.request").exception("unhandled error path=%s", request.url.path)
            response = JSONResponse(status_code=500, content={"detail": "Internal server error"})
        duration_ms = int((time.monotonic() - start) * 1000)
        response.headers["x-request-id"] = rid
        if request.url.path not in ("/healthz", "/readyz"):
            import logging

            logging.getLogger("app.request").info(
                "request %s %s -> %s (%dms)",
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
            )
        request_id_ctx.reset(token)
        return response

    app.include_router(api_router, prefix="/api/v1")
    from app.api.v1.health import healthz, readyz

    app.add_api_route("/healthz", healthz, methods=["GET"], include_in_schema=False)
    app.add_api_route("/readyz", readyz, methods=["GET"], include_in_schema=False)

    return app


app = create_app()
