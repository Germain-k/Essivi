from collections.abc import Sequence
from dataclasses import fields
from typing import Any, Generic, TypeVar
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.application.dto import Page, PageParams

E = TypeVar("E")
M = TypeVar("M")

_DB_DEFAULTED = {"created_at", "paid_at"}


class SqlRepository(Generic[E, M]):
    """Mapping générique entité <-> modèle (champs de même nom)."""

    entity_cls: type[E]
    model_cls: type[M]
    nested: frozenset[str] = frozenset()
    update_exclude: frozenset[str] = frozenset()

    def __init__(self, session: AsyncSession):
        self._s = session

    # -- mapping
    def to_entity(self, model: M) -> E:
        data = {f.name: getattr(model, f.name) for f in fields(self.entity_cls) if f.name not in self.nested}  # type: ignore[arg-type]
        return self.entity_cls(**data)

    def _apply(self, model: M, entity: E, *, creating: bool) -> None:
        for f in fields(entity):  # type: ignore[arg-type]
            if f.name in self.nested:
                continue
            if not creating and f.name in self.update_exclude:
                continue
            value = getattr(entity, f.name)
            if value is None and f.name in _DB_DEFAULTED:
                continue
            setattr(model, f.name, value)

    # -- accès
    async def get(self, id: UUID) -> E | None:
        model = await self._s.get(self.model_cls, id)
        return self.to_entity(model) if model else None

    async def get_many(self, ids: Sequence[UUID] | set[UUID]) -> list[E]:
        ids = list(ids)
        if not ids:
            return []
        rows = (await self._s.scalars(select(self.model_cls).where(self.model_cls.id.in_(ids)))).all()  # type: ignore[attr-defined]
        return [self.to_entity(m) for m in rows]

    async def add(self, entity: E) -> E:
        model = self.model_cls()
        self._apply(model, entity, creating=True)
        self._before_add(model, entity)
        self._s.add(model)
        await self._s.flush()
        return self.to_entity(model)

    async def update(self, entity: E) -> E:
        model = await self._s.get(self.model_cls, entity.id)  # type: ignore[attr-defined]
        if model is None:
            raise LookupError(f"{self.model_cls.__name__} {entity.id} introuvable")  # type: ignore[attr-defined]
        self._apply(model, entity, creating=False)
        await self._s.flush()
        return entity

    def _before_add(self, model: M, entity: E) -> None:  # point d'extension (lignes imbriquées)
        pass

    # -- pagination
    async def _page(self, stmt: Select[Any], page: PageParams) -> tuple[list[Any], int]:
        total = await self._s.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
        rows = (await self._s.scalars(stmt.limit(page.limit).offset(page.offset))).all()
        return list(rows), int(total)

    async def _paginate(self, stmt: Select[Any], page: PageParams) -> Page[E]:
        rows, total = await self._page(stmt, page)
        return Page([self.to_entity(r) for r in rows], total, page.limit, page.offset)
