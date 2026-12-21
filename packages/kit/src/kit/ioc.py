"""dishka providers for kit infrastructure.

A service's container is these plus its own providers::

    container = make_async_container(
        RuntimeProvider(),
        DatabaseProvider(settings.postgres, application_name="orders-api", constraint_errors=CONSTRAINT_ERRORS),
        RedisProvider(settings.redis),
        AuthProvider(settings.auth),
        HttpPrincipalProvider(),
        FastapiProvider(),
        *service_providers,
    )

Scopes: clients and pools are APP; the session and unit of work are REQUEST — one per HTTP request, message or task.
A service that publishes or consumes events adds ``OutboxProvider`` / ``InboxProvider`` with its own tables: they
write on the request's session, so events and inbox marks commit or roll back together with the unit of work.
"""

from collections.abc import AsyncIterator
from datetime import timedelta

from dishka import (
    AnyOf,
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType] - dishka overloads leave classmethod generics unknown
)
from fastapi import Request
from redis.asyncio import Redis
from sqlalchemy import Table
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from kit.auth.authenticator import Authenticator
from kit.auth.revocation import RedisRevocationList, RevocationList
from kit.auth.tokens import TokenVerifier, load_public_key
from kit.authz import CurrentPrincipal
from kit.db.engine import create_engine, create_session_factory
from kit.db.integrity import ConstraintErrors
from kit.db.readiness import DatabaseReadiness
from kit.db.uow import SqlUnitOfWork
from kit.http.auth import BearerPrincipal
from kit.ids import Clock, IdGenerator, SystemClock, UUIDv7Generator
from kit.inbox import EventInbox
from kit.messaging.inbox import SqlEventInbox
from kit.messaging.outbox import EventSubjects, SqlEventOutbox
from kit.outbox import EventOutbox
from kit.redis import RedisReadiness, create_redis
from kit.settings import AuthSettings, PostgresSettings, RedisSettings
from kit.uow import UnitOfWork


class RuntimeProvider(Provider):
    scope = Scope.APP

    ids = provide(UUIDv7Generator, provides=IdGenerator)
    clock = provide(SystemClock, provides=Clock)


class DatabaseProvider(Provider):
    def __init__(
        self,
        settings: PostgresSettings,
        *,
        application_name: str,
        constraint_errors: ConstraintErrors,
    ) -> None:
        super().__init__()
        self._settings = settings
        self._application_name = application_name
        self._constraint_errors = constraint_errors

    @provide(scope=Scope.APP)
    def settings(self) -> PostgresSettings:
        # The consumer process checks its subscriptions against the pool it gets.
        return self._settings

    @provide(scope=Scope.APP)
    async def engine(self) -> AsyncIterator[AsyncEngine]:
        engine = create_engine(self._settings, application_name=self._application_name)
        yield engine
        await engine.dispose()

    @provide(scope=Scope.APP)
    def session_factory(self, engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
        return create_session_factory(engine)

    @provide(scope=Scope.APP)
    def readiness(self, engine: AsyncEngine) -> DatabaseReadiness:
        return DatabaseReadiness(engine)

    @provide(scope=Scope.REQUEST)
    async def session(self, factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
        # Closing rolls back whatever was not committed by a unit of work: read-only scopes leave nothing open.
        async with factory() as session:
            yield session

    @provide(scope=Scope.REQUEST, provides=AnyOf[UnitOfWork, SqlUnitOfWork])
    def unit_of_work(self, session: AsyncSession) -> SqlUnitOfWork:
        return SqlUnitOfWork(session, self._constraint_errors)


class RedisProvider(Provider):
    def __init__(self, settings: RedisSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide(scope=Scope.APP)
    async def redis(self) -> AsyncIterator[Redis]:
        client = create_redis(self._settings)
        yield client
        await client.aclose()

    @provide(scope=Scope.APP)
    def readiness(self, redis: Redis) -> RedisReadiness:
        return RedisReadiness(redis)


class AuthProvider(Provider):
    def __init__(self, settings: AuthSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide(scope=Scope.APP)
    def verifier(self) -> TokenVerifier:
        return TokenVerifier(
            {kid: load_public_key(pem) for kid, pem in self._settings.public_keys.items()},
            issuer=self._settings.issuer,
            audience=self._settings.audience,
            leeway=timedelta(seconds=self._settings.leeway_s),
        )

    revocations = provide(RedisRevocationList, scope=Scope.APP, provides=RevocationList)
    authenticator = provide(Authenticator, scope=Scope.APP)


class HttpPrincipalProvider(Provider):
    @provide(scope=Scope.REQUEST, provides=CurrentPrincipal)
    def principal(self, request: Request, authenticator: Authenticator) -> BearerPrincipal:
        return BearerPrincipal(request, authenticator)


class OutboxProvider(Provider):
    def __init__(self, table: Table, subjects: EventSubjects) -> None:
        super().__init__()
        self._table = table
        self._subjects = subjects

    @provide(scope=Scope.REQUEST, provides=AnyOf[EventOutbox, SqlEventOutbox])
    def outbox(self, session: AsyncSession) -> SqlEventOutbox:
        return SqlEventOutbox(session, self._table, self._subjects)


class InboxProvider(Provider):
    def __init__(self, table: Table) -> None:
        super().__init__()
        self._table = table

    @provide(scope=Scope.REQUEST, provides=AnyOf[EventInbox, SqlEventInbox])
    def inbox(self, session: AsyncSession) -> SqlEventInbox:
        return SqlEventInbox(session, self._table)
