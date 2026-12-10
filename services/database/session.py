import sys
import time
import contextlib
from typing import AsyncGenerator, AsyncIterator, Optional
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool
from apps.api.config import settings

class Base(DeclarativeBase):
    pass

def _format_db_url(url: str) -> str:
    if url.startswith("sqlite:///") and not url.startswith("sqlite+aiosqlite:///"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///")
    elif url.startswith("postgresql://") and not url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql://", "postgresql+asyncpg://")
    return url

# Primary Write Engine Initialization
write_db_url = _format_db_url(settings.DATABASE_URL)
engine_kwargs = {
    "echo": settings.DEBUG,
    "future": True,
    "pool_pre_ping": True,
}

# Apply enterprise connection pool options for PostgreSQL
if "postgresql" in write_db_url:
    if settings.ENVIRONMENT == "testing":
        engine_kwargs.update({
            "poolclass": NullPool,
            "connect_args": {"server_settings": {"statement_timeout": str(settings.DB_STATEMENT_TIMEOUT_MS)}},
        })
    else:
        engine_kwargs.update({
            "pool_size": settings.DB_POOL_SIZE,
            "max_overflow": settings.DB_MAX_OVERFLOW,
            "pool_timeout": settings.DB_POOL_TIMEOUT,
            "pool_recycle": settings.DB_POOL_RECYCLE,
            "connect_args": {"server_settings": {"statement_timeout": str(settings.DB_STATEMENT_TIMEOUT_MS)}},
        })
elif "sqlite" in write_db_url:
    engine_kwargs["connect_args"] = {"timeout": 60}

engine = create_async_engine(write_db_url, **engine_kwargs)

if "sqlite" in write_db_url:
    from sqlalchemy import event
    @event.listens_for(engine.sync_engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

# Read Replica Engine Initialization (Enterprise Read/Write Isolation)
read_db_url = _format_db_url(settings.DATABASE_READ_REPLICA_URL or settings.READ_DATABASE_URL or settings.DATABASE_URL)
read_engine_kwargs = {
    "echo": settings.DEBUG,
    "future": True,
    "pool_pre_ping": True,
}
if "postgresql" in read_db_url:
    if settings.ENVIRONMENT == "testing":
        read_engine_kwargs.update({
            "poolclass": NullPool,
            "connect_args": {"server_settings": {"statement_timeout": str(settings.DB_STATEMENT_TIMEOUT_MS)}},
        })
    else:
        read_engine_kwargs.update({
            "pool_size": settings.DB_POOL_SIZE,
            "max_overflow": settings.DB_MAX_OVERFLOW,
            "pool_timeout": settings.DB_POOL_TIMEOUT,
            "pool_recycle": settings.DB_POOL_RECYCLE,
            "connect_args": {"server_settings": {"statement_timeout": str(settings.DB_STATEMENT_TIMEOUT_MS)}},
        })

read_engine = create_async_engine(read_db_url, **read_engine_kwargs)

# Session Makers
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)

AsyncReadSessionLocal = async_sessionmaker(
    bind=read_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)

async def set_tenant_context(session: AsyncSession, tenant_id: str) -> None:
    """Enterprise Multi-Tenant Row-Level Security (RLS) Transaction Scope."""
    bind = getattr(session, "bind", None)
    url_str = str(bind.url) if bind and hasattr(bind, "url") else settings.DATABASE_URL
    if "postgresql" in url_str:
        await session.execute(text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"), {"tenant_id": tenant_id})

def _is_postgres(session: AsyncSession) -> bool:
    bind = getattr(session, "bind", None)
    url_str = str(bind.url) if bind and hasattr(bind, "url") else settings.DATABASE_URL
    return "postgresql" in url_str


@contextlib.asynccontextmanager
async def tenant_scope(session: AsyncSession, tenant_id: str) -> AsyncIterator[AsyncSession]:
    """Temporarily switch the RLS tenant on a session borrowed from a caller.

    Services that receive a caller's session must not leave it pointing at a
    different tenant; the previous ``app.current_tenant_id`` is restored on exit.
    """
    if not _is_postgres(session):
        yield session
        return
    prev = (await session.execute(text("SELECT current_setting('app.current_tenant_id', true)"))).scalar()
    await set_tenant_context(session, tenant_id)
    try:
        yield session
    finally:
        if session.is_active and (prev or "") != tenant_id:
            try:
                await session.execute(
                    text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                    {"tenant_id": prev or ""},
                )
            except Exception:
                pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Primary Write Database Dependency."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            if session.is_active:
                await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                if session.is_active:
                    await session.rollback()
            except Exception:
                pass
            await session.close()

async def get_read_db() -> AsyncGenerator[AsyncSession, None]:
    """Read-Only Replica Database Dependency for high-performance read isolation."""
    async with AsyncReadSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()

async def check_db_health() -> dict:
    """Enterprise Database Health, Pool Status & Latency Monitoring."""
    start = time.perf_counter()
    try:
        async with AsyncSessionLocal() as session:
            res = await session.execute(text("SELECT 1"))
            val = res.scalar()
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "status": "healthy" if val == 1 else "unhealthy",
            "latency_ms": latency_ms,
            "read_replica_configured": settings.READ_DATABASE_URL is not None,
            "pool_size": settings.DB_POOL_SIZE,
            "max_overflow": settings.DB_MAX_OVERFLOW,
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
            "latency_ms": round((time.perf_counter() - start) * 1000, 2)
        }
