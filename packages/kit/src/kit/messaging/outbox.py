"""SQL implementation of the ``EventOutbox`` port and the outbox table every publishing service owns.

The table lives in the service's own schema; the service declares it next to its models so migrations create it::

    OUTBOX = outbox_table(Base.metadata)

Each row is one event: ``subject`` says where it goes, ``payload`` is the event as JSON (identifiers only),
``correlation_id`` ties it to the business flow that produced it. The relay publishes rows with ``published_at`` unset
and stamps them; old published rows are purged by age.
"""

from collections.abc import Mapping, Sequence
from typing import Any, cast

from pydantic_core import to_jsonable_python
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Identity,
    Index,
    MetaData,
    String,
    Table,
    Uuid,
    func,
    insert,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from kit.domain import DomainEvent
from kit.logging import current_correlation_id

# Event class -> NATS subject. Values come from the service's subject ``StrEnum``; the lookup is by exact class,
# so an event that is not routed explicitly is refused instead of guessed from a base class.
type EventSubjects = Mapping[type[DomainEvent], str]

# PostgreSQL channel names are identifiers: longer than 63 bytes they are refused by pg_notify.
_MAX_CHANNEL = 63


def outbox_table(metadata: MetaData) -> Table:
    table = Table(
        "outbox",
        metadata,
        # Identity, not the event's uuid: the relay drains in insertion order and the sequence is cheap to index.
        Column("id", BigInteger, Identity(always=True), primary_key=True),
        Column("event_id", Uuid(), nullable=False, unique=True),
        Column("subject", String(255), nullable=False),
        Column("payload", JSONB(), nullable=False),
        Column("correlation_id", String(128)),
        Column("occurred_at", DateTime(timezone=True), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("published_at", DateTime(timezone=True)),
    )
    # The relay reads only unpublished rows: the partial index stays as small as the backlog.
    Index("ix_outbox_unpublished", table.c.id, postgresql_where=table.c.published_at.is_(None))
    # The purge deletes published rows by age.
    Index("ix_outbox_published_at", table.c.published_at, postgresql_where=table.c.published_at.is_not(None))
    return table


def notify_channel(table: Table) -> str:
    """Channel the relay listens on: one per service schema, so relays of other services are not woken."""
    return f"outbox_{table.schema}"[:_MAX_CHANNEL]


class SqlEventOutbox:
    """Writes events on the unit of work's session; nothing is flushed or committed here."""

    def __init__(self, session: AsyncSession, table: Table, subjects: EventSubjects) -> None:
        self._session = session
        self._table = table
        self._subjects = subjects
        self._channel = notify_channel(table)

    async def add(self, events: Sequence[DomainEvent]) -> None:
        if not events:
            return
        correlation_id = current_correlation_id()
        # Every event is routed before anything is written: an unrouted one fails the whole unit of work.
        rows = [self._row(event, correlation_id) for event in events]
        await self._session.execute(insert(self._table), rows)
        # Delivered on commit, dropped on rollback: the relay is woken exactly by what became visible.
        await self._session.execute(select(func.pg_notify(self._channel, "")))

    def _row(self, event: DomainEvent, correlation_id: str | None) -> dict[str, Any]:
        subject = self._subjects.get(type(event))
        if subject is None:
            msg = f"{type(event).__qualname__} has no subject: add it to the service's event routing"
            raise TypeError(msg)
        return {
            "event_id": event.event_id,
            "subject": subject,
            "payload": cast("dict[str, Any]", to_jsonable_python(event)),
            "correlation_id": correlation_id,
            "occurred_at": event.occurred_at,
        }
