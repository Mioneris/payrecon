"""Write side: payments and the event feed.

The locking read takes ``FOR NO KEY UPDATE``: it shuts out other changers of the row, but not inserts whose foreign key
names it (an event's key check takes ``KEY SHARE``). It also refreshes what the session already holds
(``populate_existing``): a row read earlier in the same session would otherwise come back with that earlier read.
"""

import uuid
from collections.abc import Sequence
from typing import Final

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from kit.domain import DomainEvent
from paymock.domain.events import PaymentEvent
from paymock.domain.payment import Payment
from paymock.infrastructure.persistence.mapper import event_row, payment_row, payment_to_domain, update_payment_model
from paymock.infrastructure.persistence.models import EVENTS_SEQ, EventModel, PaymentModel

# The transaction-level advisory lock of the event feed: ASCII ``paym``. One writer of the feed at a time, held to
# commit, so the order of ``seq`` is the order of commits and the visible feed is always a prefix (D-0017, D-0018).
EVENT_FEED_LOCK_KEY: Final = 1885436269


class SqlPaymentRepository:
    """One per unit of work. ``save`` writes onto the row ``get`` loaded, so the payment must come from ``get``."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._loaded: dict[uuid.UUID, PaymentModel] = {}

    async def add_if_absent(self, payment: Payment) -> bool:
        # ON CONFLICT on the merchant's key: a repeat, or a racing twin of the same create, yields to the stored payment
        # instead of failing the unit of work; the caller reads that one and compares.
        stored = await self._session.scalar(
            insert(PaymentModel)
            .values(payment_row(payment))
            .on_conflict_do_nothing(index_elements=[PaymentModel.merchant_id, PaymentModel.idempotency_key])
            .returning(PaymentModel.id)
        )
        return stored is not None

    async def get_by_idempotency_key(self, merchant_id: uuid.UUID, idempotency_key: str) -> Payment | None:
        model = await self._session.scalar(
            select(PaymentModel).where(
                PaymentModel.merchant_id == merchant_id, PaymentModel.idempotency_key == idempotency_key
            )
        )
        return payment_to_domain(model) if model is not None else None

    async def get(self, payment_id: uuid.UUID, *, for_update: bool = False) -> Payment | None:
        statement = select(PaymentModel).where(PaymentModel.id == payment_id)
        if for_update:
            statement = statement.with_for_update(of=PaymentModel, key_share=True).execution_options(
                populate_existing=True
            )
        model = await self._session.scalar(statement)
        if model is None:
            return None
        self._loaded[model.id] = model
        return payment_to_domain(model)

    async def save(self, payment: Payment) -> None:
        model = self._loaded.get(payment.id)
        if model is None:
            msg = f"payment {payment.id} was not loaded by this repository"
            raise RuntimeError(msg)
        update_payment_model(payment, model)


class SqlEventLog:
    """Insert only: an event is never changed or removed, so the log offers nothing that would.

    ``append`` is the last write of its unit of work: it takes the feed lock, which then waits for the commit. A wait
    past ``lock_timeout`` is ``BusyError`` (the unit of work translates it), nothing is written.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(self, events: Sequence[DomainEvent]) -> None:
        if not events:
            return
        rows = [{**event_row(_payment_event(event)), "seq": EVENTS_SEQ.next_value()} for event in events]
        # The payment's change goes to the store first, so the feed lock is held for the insert alone.
        await self._session.flush()
        await self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": EVENT_FEED_LOCK_KEY})
        await self._session.execute(insert(EventModel).values(rows))


def _payment_event(event: DomainEvent) -> PaymentEvent:
    if not isinstance(event, PaymentEvent):
        msg = f"the feed holds payment events only, not {type(event).__name__}"
        raise TypeError(msg)
    return event
