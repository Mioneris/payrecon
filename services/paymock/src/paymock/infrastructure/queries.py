"""Read side of paymock: a merchant's payment, the event feed, the panel's rules and delivery journal.

The feed goes by ``seq`` ascending: rows are only appended, and ``seq`` is taken under the feed lock, so the visible
feed is a prefix that only grows and an offset stays where it was (D-0017, D-0018).
"""

import uuid
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from kit.pagination import OffsetPageRequest
from paymock.application.views import DeliveryView, EventView, FaultRuleView, PaymentView
from paymock.domain.payment import PaymentStatus
from paymock.infrastructure.persistence.mapper import (
    delivery_to_domain,
    event_to_view,
    fault_rule_to_domain,
    payment_to_domain,
)
from paymock.infrastructure.persistence.models import EventModel, FaultRuleModel, PaymentModel, WebhookDeliveryModel


class SqlPaymentQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, payment_id: uuid.UUID, merchant_id: uuid.UUID) -> PaymentView | None:
        # The merchant is part of the WHERE: someone else's payment reads as missing.
        model = await self._session.scalar(
            select(PaymentModel).where(PaymentModel.id == payment_id, PaymentModel.merchant_id == merchant_id)
        )
        return PaymentView.of(payment_to_domain(model)) if model is not None else None

    async def overdue(self, now: datetime, limit: int) -> list[uuid.UUID]:
        """Unpaid payments past their deadline, the oldest deadline first; by the partial expiry index."""
        statement = (
            select(PaymentModel.id)
            .where(PaymentModel.status == PaymentStatus.REQUIRES_PAYMENT, PaymentModel.expires_at <= now)
            .order_by(PaymentModel.expires_at)
            .limit(limit)
        )
        return list((await self._session.scalars(statement)).all())


class SqlEventQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, page: OffsetPageRequest) -> list[EventView]:
        # One statement: each event with its payment by the primary key — no query per row. Served by uq_events_seq.
        statement = (
            select(EventModel, PaymentModel)
            .join(PaymentModel, PaymentModel.id == EventModel.payment_id)
            .order_by(EventModel.seq)
            .offset(page.offset)
            .limit(page.limit)
        )
        return [event_to_view(event, payment) for event, payment in (await self._session.execute(statement)).tuples()]

    async def count(self) -> int:
        return await self._session.scalar(select(func.count()).select_from(EventModel)) or 0

    async def get(self, event_id: uuid.UUID) -> EventView | None:
        statement = (
            select(EventModel, PaymentModel)
            .join(PaymentModel, PaymentModel.id == EventModel.payment_id)
            .where(EventModel.id == event_id)
        )
        row = (await self._session.execute(statement)).tuples().first()
        return event_to_view(*row) if row is not None else None


class SqlFaultRuleQueries:
    """Live rules of the panel, newest first; spent ones stay visible (``remaining = 0``)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, page: OffsetPageRequest) -> list[FaultRuleView]:
        statement = (
            select(FaultRuleModel)
            .where(FaultRuleModel.is_deleted.is_(False))
            .order_by(FaultRuleModel.created_at.desc(), FaultRuleModel.id.desc())
            .offset(page.offset)
            .limit(page.limit)
        )
        return [FaultRuleView.of(fault_rule_to_domain(model)) for model in await self._session.scalars(statement)]

    async def count(self) -> int:
        statement = select(func.count()).select_from(FaultRuleModel).where(FaultRuleModel.is_deleted.is_(False))
        return await self._session.scalar(statement) or 0


class SqlDeliveryQueries:
    """The journal: every delivery with its event, newest first, optionally of one payment."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _of_payment[T: tuple[object, ...]](statement: Select[T], payment_id: uuid.UUID | None) -> Select[T]:
        return statement if payment_id is None else statement.where(EventModel.payment_id == payment_id)

    async def list(self, page: OffsetPageRequest, payment_id: uuid.UUID | None) -> list[DeliveryView]:
        # One statement: each delivery joined with its event by the primary key — no query per row.
        statement = self._of_payment(
            select(WebhookDeliveryModel, EventModel.type, EventModel.payment_id)
            .join(EventModel, EventModel.id == WebhookDeliveryModel.event_id)
            .order_by(WebhookDeliveryModel.created_at.desc(), WebhookDeliveryModel.id.desc())
            .offset(page.offset)
            .limit(page.limit),
            payment_id,
        )
        rows = (await self._session.execute(statement)).tuples()
        return [
            DeliveryView.of(delivery_to_domain(model), event_type=event_type, payment_id=event_payment_id)
            for model, event_type, event_payment_id in rows
        ]

    async def count(self, payment_id: uuid.UUID | None) -> int:
        statement = self._of_payment(
            select(func.count())
            .select_from(WebhookDeliveryModel)
            .join(EventModel, EventModel.id == WebhookDeliveryModel.event_id),
            payment_id,
        )
        return await self._session.scalar(statement) or 0
