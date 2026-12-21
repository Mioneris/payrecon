"""Redis client factory and readiness. Keys are always prefixed with the owning service: ``<service>:...``."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Final

from redis.asyncio import BlockingConnectionPool, Redis
from redis.exceptions import AuthenticationError, AuthorizationError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from kit.errors import UnavailableError
from kit.settings import RedisSettings

# Redis cannot be reached right now: no free connection in the pool, refused or broken connection, socket timeout,
# a server still loading its data. Any other ``RedisError`` (a failing script, a wrong type under the key) is a defect
# and stays a 500.
REDIS_OUTAGE: Final = (RedisConnectionError, RedisTimeoutError)
# Subclasses of ``ConnectionError`` that are no outage: Redis answered and refused the credentials (a wrong password or
# ACL). A repeat gets the same answer — a broken configuration, a 500, not a 503 that clients keep repeating.
REDIS_REFUSAL: Final = (AuthenticationError, AuthorizationError)


class RedisUnavailableError(UnavailableError):
    """Redis cannot be reached; nothing about the request is wrong and the same call may succeed later.

    An adapter over Redis raises it from ``REDIS_OUTAGE`` so that a use case sees an ``AppError`` and decides whether
    the outage fails the request. The contract code stays ``unavailable``.
    """


@contextmanager
def outage_as_unavailable() -> Generator[None]:
    """A Redis outage inside the block becomes ``RedisUnavailableError``; a refusal and other errors pass as is."""
    try:
        yield
    except REDIS_REFUSAL:
        raise
    except REDIS_OUTAGE as exc:
        raise RedisUnavailableError from exc


def create_redis(settings: RedisSettings) -> Redis:
    # A blocking pool: a command beyond max_connections waits for a free connection (up to pool_timeout_s) instead of
    # failing at once. The client owns the pool and closes it with itself.
    pool = BlockingConnectionPool(
        host=settings.host,
        port=settings.port,
        db=settings.db,
        password=settings.password.get_secret_value() if settings.password else None,
        decode_responses=True,
        socket_timeout=2.0,
        socket_connect_timeout=2.0,
        health_check_interval=30,
        max_connections=settings.max_connections,
        timeout=settings.pool_timeout_s,
    )
    return Redis.from_pool(pool)


class RedisReadiness:
    name = "redis"

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def check(self) -> None:
        await self._redis.ping()  # pyright: ignore[reportUnknownMemberType] - redis-py types ping as sync | async
