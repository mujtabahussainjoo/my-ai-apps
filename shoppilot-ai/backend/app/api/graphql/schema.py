"""GraphQL schema: queries + mutations sharing application services."""

from __future__ import annotations

from typing import Annotated, cast

import strawberry
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from strawberry.fastapi import GraphQLRouter
from strawberry.types import Info

from app.api.dependencies import Principal, build_principal
from app.api.graphql.context import GraphQLContext
from app.api.graphql.types import (
    CreateStoreInput,
    Forbidden,
    StoreNotFound,
    StoreResult,
    StoreType,
    TenantNotFound,
    TenantResult,
    TenantType,
    UpdateStoreInput,
    UserType,
    uuid_from_id,
)
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.rbac import PermissionCode
from app.services.auth_service import AuthService
from app.services.store_service import StoreService
from app.services.tenant_service import TenantService
from database.session import get_db


async def get_context(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GraphQLContext:
    """Build the GraphQL context (principal optional — public introspection)."""
    principal: Principal | None = None
    session_token = request.cookies.get(get_settings().session_cookie_name)
    if session_token:
        try:
            user = await AuthService(db).current_user(session_token)
            principal = build_principal(user)
        except AppError:
            principal = None
    return GraphQLContext(db=db, principal=principal, request=request)


@strawberry.type
class Query:
    """GraphQL root query."""

    @strawberry.field
    async def me(self, info: Info[GraphQLContext, None]) -> UserType | None:
        """The authenticated principal, or None."""
        principal = info.context.principal
        if principal is None:
            return None
        return UserType(
            id=strawberry.ID(str(principal.user_id)),
            email=principal.email,
            full_name="",
            is_active=True,
            is_platform_admin=principal.is_platform_admin,
            tenant_id=strawberry.ID(str(principal.tenant_id)) if principal.tenant_id else None,
            roles=sorted(principal.roles),
        )

    @strawberry.field
    async def tenant(self, info: Info[GraphQLContext, None], id: strawberry.ID) -> TenantResult:
        """Fetch a tenant (tenant-scoped; platform admin sees all)."""
        principal = info.context.require_principal()
        try:
            tenant = await TenantService(info.context.db).get_tenant(uuid_from_id(id))
        except AppError as exc:
            if exc.code == "not_found":
                return TenantNotFound(message=exc.message)
            return Forbidden(message=exc.message)
        from app.core.exceptions import AuthorizationError

        try:
            if not principal.is_platform_admin and principal.tenant_id != tenant.id:
                raise AuthorizationError()
        except AuthorizationError:
            return Forbidden()
        return TenantType.from_model(tenant)

    @strawberry.field
    async def stores(
        self, info: Info[GraphQLContext, None], page: int = 1, page_size: int = 25
    ) -> list[StoreType]:
        """The caller's stores."""
        principal = info.context.require_principal()
        if principal.tenant_id is None:
            return []
        items, _ = await StoreService(info.context.db).list_stores(
            principal.tenant_id, page=page, page_size=page_size
        )
        return [StoreType.from_model(s) for s in items]


@strawberry.type
class Mutation:
    """GraphQL root mutation."""

    @strawberry.mutation
    async def create_store(
        self, info: Info[GraphQLContext, None], input: CreateStoreInput
    ) -> StoreResult:
        """Create a store (requires stores:write)."""
        principal = info.context.require_principal()
        if not principal.has_permission(PermissionCode.STORES_WRITE):
            return Forbidden(message=f"Missing permission: {PermissionCode.STORES_WRITE.value}")
        if principal.tenant_id is None:
            return Forbidden(message="No tenant context.")
        try:
            store = await StoreService(info.context.db).create_store(
                principal.tenant_id,
                name=input.name,
                base_url=input.base_url,
                platform=input.platform,
                is_default=input.is_default,
            )
        except AppError as exc:
            if exc.code == "authorization_error":
                return Forbidden(message=exc.message)
            return Forbidden(message=exc.message)
        return StoreType.from_model(store)

    @strawberry.mutation
    async def update_store(
        self, info: Info[GraphQLContext, None], input: UpdateStoreInput
    ) -> StoreResult:
        """Update a store (requires stores:write)."""
        principal = info.context.require_principal()
        if not principal.has_permission(PermissionCode.STORES_WRITE):
            return Forbidden(message=f"Missing permission: {PermissionCode.STORES_WRITE.value}")
        if principal.tenant_id is None:
            return Forbidden(message="No tenant context.")
        try:
            store = await StoreService(info.context.db).update_store(
                principal.tenant_id,
                uuid_from_id(input.id),
                name=input.name,
                base_url=input.base_url,
                is_active=input.is_active,
                is_default=input.is_default,
            )
        except AppError as exc:
            if exc.code == "not_found":
                return StoreNotFound(message=exc.message)
            return Forbidden(message=exc.message)
        return cast(StoreResult, StoreType.from_model(store))


schema = strawberry.Schema(query=Query, mutation=Mutation)

graphql_router: GraphQLRouter[GraphQLContext, None] = GraphQLRouter(
    schema,
    context_getter=get_context,
    prefix="/graphql",
    dependencies=[Depends(get_db)],
)
