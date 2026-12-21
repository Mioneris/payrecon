"""Revocation of live tokens: an account's tokens issued up to a moment stop working.

The service that issues the tokens sets ``auth:revoked_user:{id}`` to the revocation moment R (whole Unix seconds)
whenever the account's sessions end — blocking, deletion, a new phone or password, a revoked role — for at least the
access token lifetime.
Every service checks it after the signature: a token issued at or before R is refused, one issued later passes, so a
user who signs in again is not locked out while the mark lives. The whole second R is refused: failing closed costs a
sign-in, failing open would let a stolen token through. For the same reason an unreachable Redis refuses the token
too, but as ``RedisUnavailableError`` (503): the client repeats the request instead of signing out.
"""

import logging
import math
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Final, Protocol

from redis.asyncio import Redis

from kit.redis import RedisUnavailableError, outage_as_unavailable

logger = logging.getLogger(__name__)

# Keeps the later moment: revocations of one account may be recorded in any order (parallel consumers), and an
# earlier moment arriving last must not reopen the window between the two.
_KEEP_LATER: Final = """
local current = redis.call('GET', KEYS[1])
if current and tonumber(current) and tonumber(current) >= tonumber(ARGV[1]) then
  return 0
end
redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
return 1
"""

# A mark that is not a moment refuses every token of the account until it expires.
_EVERY_TOKEN: Final = math.inf


class RevocationList(Protocol):
    async def revoked_at(self, user_id: uuid.UUID) -> float | None:
        """The revocation moment of the account in Unix seconds, or ``None`` when its tokens are not revoked.

        Raises ``UnavailableError`` when the list cannot be read: the token is not accepted unchecked.
        """
        ...


def revoked_user_key(user_id: uuid.UUID) -> str:
    return f"auth:revoked_user:{user_id}"


class NoRevocations:
    """A revocation list of an issuer that never revokes: every genuine token stands until it expires.

    For a service whose tokens nothing revokes (no account blocking, no sign-out) and which keeps no Redis for it.
    """

    async def revoked_at(self, user_id: uuid.UUID) -> float | None:  # noqa: ARG002 - the protocol's signature
        return None


class RedisRevocationList:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def revoked_at(self, user_id: uuid.UUID) -> float | None:
        with _outage_logged("revoked_at", user_id):
            mark: str | bytes | None = await self._redis.get(revoked_user_key(user_id))
        if mark is None:
            return None
        try:
            return int(mark)
        except ValueError:
            logger.warning("unreadable revocation mark refuses every token", extra={"user_id": str(user_id)})
            return _EVERY_TOKEN

    async def revoke(self, user_id: uuid.UUID, *, at: datetime, keep_for: timedelta) -> None:
        """Refuse the account's tokens issued up to ``at``; keep the mark ``keep_for`` (at least the token lifetime)."""
        with _outage_logged("revoke", user_id):
            await self._redis.eval(  # pyright: ignore[reportUnknownMemberType] - redis-py types eval as sync | async
                _KEEP_LATER, 1, revoked_user_key(user_id), int(at.timestamp()), math.ceil(keep_for.total_seconds())
            )


@contextmanager
def _outage_logged(operation: str, user_id: uuid.UUID) -> Generator[None]:
    try:
        with outage_as_unavailable():
            yield
    except RedisUnavailableError:
        logger.warning("redis unavailable", extra={"operation": operation, "user_id": str(user_id)})
        raise
