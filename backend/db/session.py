"""Database engine & session management (Async + Sync) supporting PostgreSQL and SQLite."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from core.config import settings

Base = declarative_base()

_is_sqlite_async = settings.DATABASE_URL.startswith("sqlite")
_is_sqlite_sync = settings.SYNC_DATABASE_URL.startswith("sqlite")

async_engine_kwargs: dict = {"echo": False, "future": True}
if not _is_sqlite_async:
    async_engine_kwargs["pool_pre_ping"] = True

sync_engine_kwargs: dict = {"echo": False}
if not _is_sqlite_sync:
    sync_engine_kwargs["pool_pre_ping"] = True

async_engine = create_async_engine(settings.DATABASE_URL, **async_engine_kwargs)
async_session = async_sessionmaker(
    bind=async_engine,
    expire_on_commit=False,
    class_=AsyncSession,
)

sync_engine = create_engine(settings.SYNC_DATABASE_URL, **sync_engine_kwargs)
SessionLocal = sessionmaker(bind=sync_engine, autoflush=False, autocommit=False)


async def get_db():
    async with async_session() as session:
        yield session


async def init_db() -> None:
    """Create all database tables idempotently."""
    import models  # noqa: F401 - register all SQLAlchemy models on Base.metadata

    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
