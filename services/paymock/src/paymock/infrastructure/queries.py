"""Read side of paymock: a merchant's payment and the event feed.

The feed goes by ``seq`` ascending: rows are only appended, and ``seq`` is taken under the feed lock, so the visible
feed is a prefix that only grows and an offset stays where it was (D-0017, D-0018).
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from kit.pagination import OffsetPageRequest
from paymock.application.views import EventView, PaymentView
from paymock.infrastructure.persistence.mapper import event_to_view, payment_to_domain
from paymock.infrastructure.persistence.models import EventModel, PaymentModel


class SqlPaymentQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, payment_id: uuid.UUID, merchant_id: uuid.UUID) -> PaymentView | None:
        # The merchant is part of the WHERE: someone else's payment reads as missing.
        model = await self._session.scalar(
            select(PaymentModel).where(PaymentModel.id == payment_id, PaymentModel.merchant_id == merchant_id)
        )
        return PaymentView.of(payment_to_domain(model)) if model is not None else None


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
