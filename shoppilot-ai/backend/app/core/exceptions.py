"""Domain exception hierarchy and structured error responses.

All API errors use a common envelope:
    {"error": {"code": ..., "message": ..., "details": ...}}
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base class for all platform errors."""

    code: str = "internal_error"
    status_code: int = 500
    message: str = "An unexpected error occurred."

    def __init__(
        self, message: str | None = None, *, details: dict[str, Any] | None = None
    ) -> None:
        if message is not None:
            self.message = message
        super().__init__(self.message)
        self.details = details or {}


class ConfigurationError(AppError):
    """A required integration is not configured (explicit, structured)."""

    code = "configuration_error"
    status_code = 503
    message = "A required integration is not configured."


class AuthenticationError(AppError):
    """Missing or invalid credentials."""

    code = "authentication_error"
    status_code = status.HTTP_401_UNAUTHORIZED
    message = "Authentication is required."


class AuthorizationError(AppError):
    """Authenticated but not permitted for this operation."""

    code = "authorization_error"
    status_code = status.HTTP_403_FORBIDDEN
    message = "You are not allowed to perform this operation."


class NotFoundError(AppError):
    """Requested resource does not exist."""

    code = "not_found"
    status_code = status.HTTP_404_NOT_FOUND
    message = "Resource not found."


class ValidationFailedError(AppError):
    """Domain-level validation failure (distinct from schema validation)."""

    code = "validation_error"
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    message = "Request payload failed validation."


class ConflictError(AppError):
    """Resource state conflict (e.g. duplicate key, stale version)."""

    code = "conflict"
    status_code = status.HTTP_409_CONFLICT
    message = "Resource state conflict."


class RateLimitError(AppError):
    """Rate limit exceeded at the service level."""

    code = "rate_limit_exceeded"
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    message = "Rate limit exceeded."


class GuardrailBlockedError(AppError):
    """A guardrail blocked the request/response."""

    code = "guardrail_blocked"
    status_code = status.HTTP_400_BAD_REQUEST
    message = "The request was blocked by a content policy."


def error_response(status_code: int, code: str, message: str, details: Any = None) -> JSONResponse:
    """Build the standardized error envelope."""
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details}},
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach standardized handlers for all AppErrors and validation errors."""

    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.details or None)

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "schema_validation_error",
            "Request schema validation failed.",
            exc.errors(),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        import structlog

        structlog.get_logger(__name__).error(
            "unhandled.exception", path=request.url.path, error=str(exc), exc_info=True
        )
        return error_response(500, "internal_error", "An unexpected error occurred.")
