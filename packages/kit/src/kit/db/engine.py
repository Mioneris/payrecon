"""Engine and session factory. One session per unit of work scope (HTTP request, message, task)."""

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from kit.settings import PostgresSettings


def database_url(settings: PostgresSettings) -> URL:
    return URL.create(
        "postgresql+asyncpg",
        username=settings.user,
        password=settings.password.get_secret_value(),
        host=settings.host,
        port=settings.port,
        database=settings.db,
    )


def create_engine(settings: PostgresSettings, *, application_name: str) -> AsyncEngine:
    return create_async_engine(
        database_url(settings),
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
        pool_timeout=settings.pool_timeout_s,
        pool_pre_ping=True,
        connect_args={
            # Connection attempt deadline: an unreachable server must fail fast, not after the OS TCP timeout.
            "timeout": settings.connect_timeout_s,
            "server_settings": {
                "application_name": application_name,
                "statement_timeout": str(settings.statement_timeout_ms),
                "lock_timeout": str(settings.lock_timeout_ms),
                # A forgotten open transaction would block vacuum and hold locks; the server cuts it off.
                "idle_in_transaction_session_timeout": str(settings.statement_timeout_ms * 4),
            },
        },
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: entities mapped before commit stay readable after it without lazy IO.
    # autoflush=False: writes reach the database at explicit flush/commit points only.
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
