"""Authentication endpoints: login, logout, me, password change.

CSRF is enforced on cookie-authenticated mutations via ``require_csrf``.
The login endpoint itself does not require it (no session exists yet);
login CSRF is mitigated by SameSite=Lax on the session cookie.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.api.dependencies import DbDep, PrincipalDep, SessionCookies, get_cookies, require_csrf
from app.api.rest.v1.schemas import ChangePasswordRequest, LoginRequest, UserOut
from app.core.config import get_settings
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Auth"])

SessionCookiesDep = Annotated[SessionCookies, Depends(get_cookies)]


def _auth_cookies(response: Response, token: str, csrf: str) -> None:
    """Set the HTTP-only session cookie + JS-readable CSRF cookie."""
    settings = get_settings()
    max_age = settings.session_ttl_minutes * 60
    secure = settings.is_production
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=max_age,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf,
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    """Remove auth cookies."""
    settings = get_settings()
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")


@router.post("/login", response_model=UserOut)
async def login(payload: LoginRequest, request: Request, db: DbDep) -> JSONResponse:
    """Authenticate and establish a session (HTTP-only cookie)."""
    result = await AuthService(db).login(
        payload.email,
        payload.password,
        ip=(request.client.host if request.client else None),
        user_agent=request.headers.get("user-agent"),
    )
    body = JSONResponse(
        content={
            "id": str(result.user.id),
            "email": result.user.email,
            "full_name": result.user.full_name,
            "is_active": result.user.is_active,
            "is_platform_admin": result.user.is_platform_admin,
            "tenant_id": str(result.user.tenant_id) if result.user.tenant_id else None,
            "roles": sorted(r.name for r in result.user.roles),
            "last_login_at": result.user.last_login_at.isoformat()
            if result.user.last_login_at
            else None,
        }
    )
    _auth_cookies(body, result.session_token, result.csrf_token)
    return body


@router.post("/logout", status_code=204, dependencies=[Depends(require_csrf)])
async def logout(db: DbDep, cookies: SessionCookiesDep) -> Response:
    """Revoke the current session."""
    if cookies.session_token:
        await AuthService(db).logout(cookies.session_token)
    response = Response(status_code=204)
    _clear_auth_cookies(response)
    return response


@router.get("/me", response_model=UserOut)
async def me(principal: PrincipalDep) -> UserOut:
    """Return the authenticated principal."""
    return UserOut(
        id=principal.user_id,
        email=principal.email,
        full_name="",
        is_active=True,
        is_platform_admin=principal.is_platform_admin,
        tenant_id=principal.tenant_id,
        roles=sorted(principal.roles),
        last_login_at=None,
    )


@router.post("/password", status_code=204, dependencies=[Depends(require_csrf)])
async def change_password(
    payload: ChangePasswordRequest, principal: PrincipalDep, db: DbDep
) -> Response:
    """Change own password (revokes all sessions)."""
    await AuthService(db).change_password(
        principal.user_id, payload.current_password, payload.new_password
    )
    return Response(status_code=204)
