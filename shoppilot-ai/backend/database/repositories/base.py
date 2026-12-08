"""Generic repository helpers.

Repositories own all database access; services orchestrate them.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any, ClassVar, Generic, TypeVar, cast

from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncSession

from database.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """CRUD repository with tenant scoping hooks."""

    model: ClassVar[type[Base]]

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, entity_id: uuid.UUID) -> ModelT | None:
        """Fetch by primary key."""
        model_type = cast("type[ModelT]", self.model)
        entity: ModelT | None = await self.db.get(model_type, entity_id)
        return entity

    async def add(self, entity: ModelT) -> ModelT:
        """Stage a new entity (committed at the service/request boundary)."""
        self.db.add(entity)
        await self.db.flush()
        return entity

    async def delete(self, entity: ModelT) -> None:
        """Hard delete; prefer soft delete where the model supports it."""
        await self.db.delete(entity)
        await self.db.flush()

    @classmethod
    def _apply_filters(cls, stmt: Select[Any], filters: dict[str, Any] | None) -> Select[Any]:
        """Apply equality filters (validated against mapped columns)."""
        if filters:
            for attr, value in filters.items():
                column = getattr(cls.model, attr, None)
                if column is None:
                    raise ValueError(f"Unknown filter field for {cls.model.__name__}: {attr}")
                stmt = stmt.where(column == value)
        return stmt


class PaginatedResult(Generic[ModelT]):
    """Page envelope used by list endpoints and GraphQL connections."""

    def __init__(self, items: Sequence[ModelT], total: int, page: int, page_size: int) -> None:
        self.items = items
        self.total = total
        self.page = page
        self.page_size = page_size
