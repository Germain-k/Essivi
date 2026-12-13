"""Création du moteur SQLAlchemy async, avec les réglages propres à Supabase."""

from uuid import uuid4

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings


def normalize_database_url(url: str) -> str:
    """Accepte l'URL telle que fournie par Supabase (postgresql:// ou postgres://)."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    return url


def build_engine(settings: Settings, url: str | None = None) -> AsyncEngine:
    db_url = normalize_database_url(url or settings.database_url)
    parsed = make_url(db_url)
    kwargs: dict = {"echo": settings.db_echo}
    if parsed.get_backend_name() == "postgresql":
        connect_args: dict = {}
        if settings.db_pooler_mode == "transaction":
            # Pooler Supabase (port 6543, pgbouncer en mode transaction) :
            # pas de prepared statements persistants, et le pool applicatif est délégué à Supabase.
            connect_args = {
                "statement_cache_size": 0,
                "prepared_statement_cache_size": 0,
                "prepared_statement_name_func": lambda: f"__asyncpg_{uuid4()}__",
            }
            kwargs["poolclass"] = NullPool
        else:
            kwargs.update(
                pool_size=settings.db_pool_size, max_overflow=settings.db_max_overflow,
                pool_pre_ping=True, pool_recycle=1800,
            )
        kwargs["connect_args"] = connect_args
    return create_async_engine(db_url, **kwargs)


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
