"""SQL implementation of the ``EventInbox`` port and the inbox table every consuming service owns.

Declared next to the service's models so its migrations create it::

    INBOX = inbox_table(Base.metadata)

One row per (consumer, event): two consumers of one service react to the same event independently. Marks are kept
for ``retention`` — longer than any redelivery of an event can take — then purged in batches.
"""

import logging
import uuid
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import Column, CursorResult, DateTime, Index, MetaData, String, Table, Uuid, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def inbox_table(metadata: MetaData) -> Table:
    table = Table(
        "inbox",
        metadata,
        Column("consumer", String(128), primary_key=True),
        Column("event_id", Uuid(), primary_key=True),
        Column("received_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    )
    Index("ix_inbox_received_at", table.c.received_at)
    return table


class SqlEventInbox:
    """Writes the mark on the unit of work's session; nothing is committed here."""

    def __init__(self, session: AsyncSession, table: Table) -> None:
        self._session = session
        self._table = table

    async def accept(self, *, consumer: str, event_id: uuid.UUID) -> bool:
        # A concurrent duplicate waits on the primary key until the first transaction ends, then sees the conflict.
        inserted = await self._session.scalar(
            insert(self._table)
            .values(consumer=consumer, event_id=event_id)
            .on_conflict_do_nothing()
            .returning(self._table.c.event_id)
        )
        if inserted is None:
            # Logged here once, so no reaction of any service has to repeat it.
            logger.info("repeated event skipped", extra={"consumer": consumer, "event_id": str(event_id)})
            return False
        return True


async def purge_inbox_once(
    sessions: async_sessionmaker[AsyncSession],
    table: Table,
    *,
    retention: timedelta,
    batch: int,
) -> int:
    """Delete up to ``batch`` marks older than ``retention``; the count deleted."""
    oldest = (
        select(table.c.consumer, table.c.event_id)
        .where(table.c.received_at < func.now() - retention)
        .order_by(table.c.received_at)
        .limit(batch)
        .subquery()
    )
    statement = delete(table).where(
        table.c.consumer == oldest.c.consumer,
        table.c.event_id == oldest.c.event_id,
    )
    async with sessions() as session, session.begin():
        result = await session.execute(statement)
    return cast("CursorResult[Any]", result).rowcount
