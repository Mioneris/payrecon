"""The inbox marks of the shop: purged in batches once older than the retention (D-0030, the kit's design)."""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kit.messaging.inbox import purge_inbox_once
from shop.infrastructure.persistence.models import INBOX


class SqlInboxMarks:
    """Hard delete of technical marks, not of the shop's data: a mark only keeps a redelivery from applying twice."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def purge(self, *, older_than: timedelta, batch: int) -> int:
        return await purge_inbox_once(self._sessions, INBOX, retention=older_than, batch=batch)
