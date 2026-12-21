"""Relay: outbox rows onto the bus, in write order, each exactly once on the bus.

One batch is claimed, published and marked in ONE transaction. That is a call to the bus inside a transaction —
the single exception to "external calls after commit", on purpose:

- the mark must follow the PubAck: marking first and dying before the publish would lose the event;
- the rows must stay locked between the two, or a second relay would publish them again.

The publish timeout bounds how long the transaction stays open. A failure after a PubAck and before the commit
publishes those events again on the next cycle; JetStream drops the repeats by message id (the event id).

Every replica of the relay process runs this loop. A transaction-level advisory lock per service schema lets one
replica publish at a time — the rows then leave in id order — and is released by the commit, the rollback or the
death of the pod. ``SKIP LOCKED`` stays as the second guard against a double publish.
"""

import asyncio
import contextlib
import logging
from datetime import timedelta
from typing import Any, Protocol, cast

from sqlalchemy import CursorResult, Table, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kit.messaging.publisher import OutboxMessage

logger = logging.getLogger(__name__)


class EventPublisher(Protocol):
    async def publish(self, message: OutboxMessage) -> None: ...


def relay_lock_key(table: Table) -> str:
    """Key of the publishing lock, hashed by PostgreSQL ``hashtext``: one lock per service schema."""
    return f"outbox-relay:{table.schema}"


class Relay:
    def __init__(  # noqa: PLR0913 - every argument is a separate knob of the loop
        self,
        sessions: async_sessionmaker[AsyncSession],
        table: Table,
        publisher: EventPublisher,
        *,
        batch_size: int,
        poll_interval_s: float,
        wakeup: asyncio.Event,
    ) -> None:
        self._sessions = sessions
        self._table = table
        self._publisher = publisher
        self._batch_size = batch_size
        self._poll_interval_s = poll_interval_s
        self._wakeup = wakeup

    async def publish_once(self) -> int:
        """Publish one batch; the number of events published (0 — nothing to do, or another replica publishes)."""
        table = self._table
        async with self._sessions() as session, session.begin():
            leader = await session.scalar(select(func.pg_try_advisory_xact_lock(func.hashtext(relay_lock_key(table)))))
            if not leader:
                return 0
            rows = (
                await session.execute(
                    select(table.c.id, table.c.event_id, table.c.subject, table.c.payload, table.c.correlation_id)
                    .where(table.c.published_at.is_(None))
                    .order_by(table.c.id)
                    .limit(self._batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            for row in rows:
                await self._publisher.publish(
                    OutboxMessage(
                        event_id=row.event_id,
                        subject=row.subject,
                        payload=cast("dict[str, Any]", row.payload),
                        correlation_id=row.correlation_id,
                    )
                )
            if rows:
                await session.execute(
                    update(table).where(table.c.id.in_([row.id for row in rows])).values(published_at=func.now())
                )
        return len(rows)

    async def run(self) -> None:
        """Forever: drain while batches come full, then wait for a commit notification or the poll timer."""
        while True:
            published = await self.publish_once()
            if published:
                logger.info("events published", extra={"count": published})
            if published >= self._batch_size:
                continue
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wakeup.wait(), self._poll_interval_s)
            # Cleared before the next batch is read: a notification after this point sets it again.
            self._wakeup.clear()

    async def purge_once(self, *, retention: timedelta, batch: int) -> int:
        """Delete up to ``batch`` events sent longer than ``retention`` ago; the count deleted.

        Unsent rows are never purged, however old: losing them is losing the event.
        """
        table = self._table
        oldest = (
            select(table.c.id)
            .where(table.c.published_at < func.now() - retention)
            .order_by(table.c.published_at)
            .limit(batch)
        )
        async with self._sessions() as session, session.begin():
            result = await session.execute(delete(table).where(table.c.id.in_(oldest.scalar_subquery())))
        return cast("CursorResult[Any]", result).rowcount

    async def run_purge(self, *, retention: timedelta, batch: int, interval_s: float) -> None:
        """Forever: purge in batches until less than a full batch is left, then sleep."""
        while True:
            purged = await self.purge_once(retention=retention, batch=batch)
            if purged:
                logger.info("sent events purged", extra={"count": purged})
            if purged < batch:
                await asyncio.sleep(interval_s)
