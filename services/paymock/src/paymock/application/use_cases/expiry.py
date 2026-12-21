"""Expiry of unpaid payments: a periodic reconciliation is the only path (D-0024, no timer and so no grace).

Each payment goes through ``ExpirePayment`` in its own transaction: one payment that cannot be expired now does not
hold back the rest, and the next run tries it again.
"""

import logging
import uuid
from typing import Final

from kit.errors import AppError
from kit.ids import Clock
from kit.uow import UnitOfWork
from paymock.application.ports import EventLog, PaymentQueries, PaymentRepository
from paymock.application.use_cases.deliveries import PlanDeliveries
from paymock.domain.errors import PaymentNotFoundError

logger = logging.getLogger(__name__)

BATCH: Final = 100


class ExpirePayment:
    """Expire one payment if it still awaits payment past its deadline; a settled one is left as it is."""

    def __init__(
        self,
        *,
        uow: UnitOfWork,
        payments: PaymentRepository,
        events: EventLog,
        plan: PlanDeliveries,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._payments = payments
        self._events = events
        self._plan = plan
        self._clock = clock

    async def __call__(self, payment_id: uuid.UUID) -> None:
        async with self._uow:
            payment = await self._payments.get(payment_id, for_update=True)
            if payment is None:
                raise PaymentNotFoundError(extra={"payment_id": str(payment_id)})
            now = self._clock.now()
            payment.expire(now=now)
            recorded = payment.pull_events()
            if not recorded:
                logger.info("expiry of a settled payment ignored", extra={"payment_id": str(payment_id)})
                return
            await self._payments.save(payment)
            await self._events.append(recorded)
            await self._plan(recorded, now)


class ExpireOverduePayments:
    """Periodic: expire unpaid payments past their deadline, a batch per run."""

    def __init__(self, *, uow: UnitOfWork, queries: PaymentQueries, expire: ExpirePayment, clock: Clock) -> None:
        self._uow = uow
        self._queries = queries
        self._expire = expire
        self._clock = clock

    async def __call__(self) -> None:
        async with self._uow:
            overdue = await self._queries.overdue(self._clock.now(), BATCH)
        for payment_id in overdue:
            try:
                await self._expire(payment_id)
            except AppError:
                logger.warning(
                    "overdue payment not expired, the next run tries again",
                    exc_info=True,
                    extra={"payment_id": str(payment_id)},
                )
