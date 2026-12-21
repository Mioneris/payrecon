"""Webhook deliveries (D-0024): planned with the event, leased by the dispatcher, sent by the worker.

The table is the queue. A delivery row is written in the transaction of its event, so a committed event always has its
delivery and a rolled-back one never does. The dispatcher leases due rows and hands them to the worker after the commit;
a lost hand-over only waits for the lease to end. The worker sends outside any transaction and writes the outcome only
if the delivery still waits for the same attempt, so a repeated task never counts an attempt twice.
"""

import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Final

from kit.domain import DomainEvent
from kit.ids import Clock, IdGenerator
from kit.uow import UnitOfWork
from paymock.application.ports import (
    CurrentMerchant,
    DeliveryQueue,
    DeliveryRepository,
    EventQueries,
    FaultRuleRepository,
    WebhookSender,
)
from paymock.application.views import DeliveryView
from paymock.domain.deliveries import DeliveryStatus, RetrySchedule, WebhookDelivery
from paymock.domain.errors import EventNotFoundError
from paymock.domain.events import PaymentEvent

logger = logging.getLogger(__name__)

BATCH: Final = 100
MAX_BATCHES_PER_RUN: Final = 10
LEASE_MARGIN: Final = timedelta(seconds=30)


class PlanDeliveries:
    """Inside the unit of work of the events, after they are appended: one delivery per event, by the rule that applies.

    Runs under the feed lock the append holds to commit, so two events never spend the same use of a rule.
    """

    def __init__(self, *, rules: FaultRuleRepository, deliveries: DeliveryRepository, ids: IdGenerator) -> None:
        self._rules = rules
        self._deliveries = deliveries
        self._ids = ids

    async def __call__(self, events: Sequence[DomainEvent], now: datetime) -> None:
        for event in events:
            if not isinstance(event, PaymentEvent):
                msg = f"webhooks carry payment events only, not {type(event).__name__}"
                raise TypeError(msg)
            rule = await self._rules.matching(event.type, event.payment_id)
            if rule is not None:
                rule.consume()
                await self._rules.save(rule)
            await self._deliveries.add(
                WebhookDelivery.plan(delivery_id=self._ids.new_id(), event_id=event.event_id, rule=rule, now=now)
            )


class DispatchDueDeliveries:
    """Periodic: lease due deliveries and hand each to a worker, batch by batch while batches come full."""

    def __init__(
        self, *, uow: UnitOfWork, deliveries: DeliveryRepository, queue: DeliveryQueue, clock: Clock, lease: timedelta
    ) -> None:
        self._uow = uow
        self._deliveries = deliveries
        self._queue = queue
        self._clock = clock
        self._lease = lease

    async def __call__(self) -> None:
        for _ in range(MAX_BATCHES_PER_RUN):
            now = self._clock.now()
            async with self._uow:
                claimed = await self._deliveries.claim_due(now=now, lease_until=now + self._lease, limit=BATCH)
            # After the commit: a worker must see the lease, and a failed hand-over only waits for it to end.
            for delivery in claimed:
                await self._queue.enqueue(delivery_id=delivery.id, attempt=delivery.attempt, claimed_at=now)
            if len(claimed) < BATCH:
                return


class DeliverWebhook:
    """One attempt: read, send outside a transaction, record the outcome if the attempt is still the current one.

    A failed HTTP attempt is an outcome written to the row; only an infrastructure failure (the database) raises,
    and the task's retry is then safe by the attempt check.
    """

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        deliveries: DeliveryRepository,
        events: EventQueries,
        sender: WebhookSender,
        clock: Clock,
        schedule: RetrySchedule,
    ) -> None:
        self._uow = uow
        self._deliveries = deliveries
        self._events = events
        self._sender = sender
        self._clock = clock
        self._schedule = schedule

    async def __call__(self, *, delivery_id: uuid.UUID, attempt: int) -> None:
        log = {"delivery_id": str(delivery_id), "attempt": attempt}
        async with self._uow:
            delivery = await self._deliveries.get(delivery_id)
            event = None if delivery is None else await self._events.get(delivery.event_id)
        if delivery is None or event is None:
            logger.warning("webhook delivery or its event not found", extra=log)
            return
        if not _awaits(delivery, attempt):
            logger.info("webhook attempt already done", extra={**log, "status": str(delivery.status)})
            return
        result = await self._sender.send(event)
        async with self._uow:
            current = await self._deliveries.get(delivery_id, for_update=True)
            if current is None or not _awaits(current, attempt):
                logger.info("webhook attempt outcome is stale, not recorded", extra=log)
                return
            now = self._clock.now()
            if result.failure is None and result.code is not None:
                current.record_success(code=result.code, now=now)
            elif result.failure is not None:
                current.record_failure(failure=result.failure, code=result.code, now=now, schedule=self._schedule)
            else:
                msg = f"send result without a code or a failure: {result!r}"
                raise RuntimeError(msg)
            await self._deliveries.save(current)
        logger.info(
            "webhook attempt recorded",
            extra={**log, "status": str(current.status), "response_code": result.code, "failure": result.failure},
        )


def _awaits(delivery: WebhookDelivery, attempt: int) -> bool:
    return delivery.status is DeliveryStatus.SCHEDULED and delivery.attempt == attempt


class RedeliverEvent:
    """From the panel: one more delivery of an event, past the fault rules (D-0026)."""

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        deliveries: DeliveryRepository,
        events: EventQueries,
        merchant: CurrentMerchant,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._deliveries = deliveries
        self._events = events
        self._merchant = merchant
        self._ids = ids
        self._clock = clock

    async def __call__(self, event_id: uuid.UUID) -> DeliveryView:
        await self._merchant.get()
        async with self._uow:
            event = await self._events.get(event_id)
            if event is None:
                raise EventNotFoundError(extra={"event_id": str(event_id)})
            delivery = WebhookDelivery.manual(delivery_id=self._ids.new_id(), event_id=event_id, now=self._clock.now())
            await self._deliveries.add(delivery)
        return DeliveryView.of(delivery, event_type=event.type, payment_id=event.payment.id)
