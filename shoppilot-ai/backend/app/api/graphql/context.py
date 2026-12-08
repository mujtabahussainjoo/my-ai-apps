"""GraphQL context — carries the request, db session and principal."""

from __future__ import annotations

from typing import Any

from strawberry.fastapi import BaseContext

from app.api.dependencies import Principal


class GraphQLContext(BaseContext):
    """Context passed to every resolver (BaseContext gives request/backwards refs)."""

    def __init__(self, db: Any, principal: Principal | None, request: Any = None) -> None:
        super().__init__()
        self.db = db
        self.principal = principal
        self.request = request

    def require_principal(self) -> Principal:
        """Raise when unauthenticated."""
        from app.core.exceptions import AuthenticationError

        if self.principal is None:
            raise AuthenticationError("Authentication is required.")
        return self.principal
