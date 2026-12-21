"""Write side: payments, the event feed, fault rules and webhook deliveries.

The locking read takes ``FOR NO KEY UPDATE``: it shuts out other changers of the row, but not inserts whose foreign key
names it (an event's key check takes ``KEY SHARE``). It also refreshes what the session already holds
(``populate_existing``): a row read earlier in the same session would otherwise come back with that earlier read.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Final

from sqlalchemy import or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from kit.domain import DomainEvent
from paymock.application.views import ClaimedDelivery
from paymock.domain.deliveries import DeliveryStatus, WebhookDelivery
from paymock.domain.events import EventType, PaymentEvent
from paymock.domain.faults import FaultRule
from paymock.domain.payment import Payment
from paymock.infrastructure.persistence.mapper import (
    delivery_row,
    delivery_to_domain,
    event_row,
    fault_rule_row,
    fault_rule_to_domain,
    payment_row,
    payment_to_domain,
    update_delivery_model,
    update_fault_rule_model,
    update_payment_model,
)
from paymock.infrastructure.persistence.models import (
    EVENTS_SEQ,
    EventModel,
    FaultRuleModel,
    PaymentModel,
    WebhookDeliveryModel,
)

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


class SqlFaultRuleRepository:
    """One per unit of work. ``save`` writes onto the row ``get`` or ``matching`` loaded."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._loaded: dict[uuid.UUID, FaultRuleModel] = {}

    async def add(self, rule: FaultRule) -> None:
        await self._session.execute(insert(FaultRuleModel).values(fault_rule_row(rule)))

    async def get(self, rule_id: uuid.UUID, *, for_update: bool = False) -> FaultRule | None:
        """A live rule; a deleted one reads as missing."""
        statement = select(FaultRuleModel).where(FaultRuleModel.id == rule_id, FaultRuleModel.is_deleted.is_(False))
        if for_update:
            statement = statement.with_for_update(of=FaultRuleModel, key_share=True).execution_options(
                populate_existing=True
            )
        return self._remember(await self._session.scalar(statement))

    async def matching(self, event_type: EventType, payment_id: uuid.UUID) -> FaultRule | None:
        """The rule that applies to the event, locked until the commit, or ``None``.

        The order is ``pick`` of the domain in SQL: the payment's rules, then by type, then the oldest, then the
        lowest id. Candidates are the payment's rules (``ix_fault_rules_payment_id``) and the rules of no payment.
        """
        statement = (
            select(FaultRuleModel)
            .where(
                FaultRuleModel.is_deleted.is_(False),
                or_(FaultRuleModel.remaining.is_(None), FaultRuleModel.remaining > 0),
                or_(FaultRuleModel.event_type.is_(None), FaultRuleModel.event_type == event_type),
                or_(FaultRuleModel.payment_id.is_(None), FaultRuleModel.payment_id == payment_id),
            )
            .order_by(
                FaultRuleModel.payment_id.is_(None),
                FaultRuleModel.event_type.is_(None),
                FaultRuleModel.created_at,
                FaultRuleModel.id,
            )
            .limit(1)
            .with_for_update(of=FaultRuleModel, key_share=True)
            .execution_options(populate_existing=True)
        )
        return self._remember(await self._session.scalar(statement))

    async def save(self, rule: FaultRule) -> None:
        model = self._loaded.get(rule.id)
        if model is None:
            msg = f"fault rule {rule.id} was not loaded by this repository"
            raise RuntimeError(msg)
        update_fault_rule_model(rule, model)

    def _remember(self, model: FaultRuleModel | None) -> FaultRule | None:
        if model is None:
            return None
        self._loaded[model.id] = model
        return fault_rule_to_domain(model)


class SqlDeliveryRepository:
    """One per unit of work. ``save`` writes onto the row ``get`` loaded."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._loaded: dict[uuid.UUID, WebhookDeliveryModel] = {}

    async def add(self, delivery: WebhookDelivery) -> None:
        await self._session.execute(insert(WebhookDeliveryModel).values(delivery_row(delivery)))

    async def get(self, delivery_id: uuid.UUID, *, for_update: bool = False) -> WebhookDelivery | None:
        statement = select(WebhookDeliveryModel).where(WebhookDeliveryModel.id == delivery_id)
        if for_update:
            statement = statement.with_for_update(of=WebhookDeliveryModel, key_share=True).execution_options(
                populate_existing=True
            )
        model = await self._session.scalar(statement)
        if model is None:
            return None
        self._loaded[model.id] = model
        return delivery_to_domain(model)

    async def save(self, delivery: WebhookDelivery) -> None:
        model = self._loaded.get(delivery.id)
        if model is None:
            msg = f"delivery {delivery.id} was not loaded by this repository"
            raise RuntimeError(msg)
        update_delivery_model(delivery, model)

    async def claim_due(self, *, now: datetime, lease_until: datetime, limit: int) -> list[ClaimedDelivery]:
        """Lease up to ``limit`` due deliveries in one statement: they are not due again until ``lease_until``.

        The batch is a ``MATERIALIZED`` CTE: computed once, so the UPDATE never takes more than ``limit`` rows
        (canon persistence § «Грабли»). ``SKIP LOCKED`` lets a parallel claim or a worker's write go on without
        waiting; the order of the batch is not guaranteed under it (D-0024).
        """
        due = (
            select(WebhookDeliveryModel.id)
            .where(WebhookDeliveryModel.status == DeliveryStatus.SCHEDULED, WebhookDeliveryModel.next_attempt_at <= now)
            .order_by(WebhookDeliveryModel.next_attempt_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
            .cte("due")
            .prefix_with("MATERIALIZED")
        )
        statement = (
            update(WebhookDeliveryModel)
            .where(WebhookDeliveryModel.id == due.c.id)
            .values(next_attempt_at=lease_until)
            .returning(WebhookDeliveryModel.id, WebhookDeliveryModel.attempt)
            .execution_options(synchronize_session=False)
        )
        rows = (await self._session.execute(statement)).tuples()
        return [ClaimedDelivery(id=delivery_id, attempt=attempt) for delivery_id, attempt in rows]
