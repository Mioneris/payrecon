"""Commands of paymock.

A command that writes is one unit of work. The merchant is resolved before the transaction (a bad key costs no
database round trip); everything the write relies on is read inside it. No outbox: the facts have no consumer in the
broker — the merchant reads them from the event feed and from webhooks, whose deliveries are written with the event
(D-0024).
"""

import hmac
import uuid
from datetime import timedelta
from decimal import Decimal

from kit.ids import Clock, IdGenerator
from kit.uow import UnitOfWork
from paymock.application.ports import ClientSecrets, CurrentMerchant, EventLog, PaymentRepository
from paymock.application.use_cases.deliveries import PlanDeliveries
from paymock.application.views import CreatedPaymentView, PaymentView
from paymock.domain.errors import IdempotencyKeyReusedError, PaymentNotFoundError
from paymock.domain.money import Money
from paymock.domain.payment import Payment


class CreatePayment:
    """Idempotent by the merchant's key: a repeat with the same parameters answers the payment as it is now."""

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        payments: PaymentRepository,
        merchant: CurrentMerchant,
        secrets: ClientSecrets,
        ids: IdGenerator,
        clock: Clock,
        ttl: timedelta,
    ) -> None:
        self._uow = uow
        self._payments = payments
        self._merchant = merchant
        self._secrets = secrets
        self._ids = ids
        self._clock = clock
        self._ttl = ttl

    async def __call__(self, *, amount: Decimal, merchant_reference: str, idempotency_key: str) -> CreatedPaymentView:
        merchant = await self._merchant.get()
        payment = Payment.create(
            payment_id=self._ids.new_id(),
            merchant_id=merchant.id,
            merchant_reference=merchant_reference,
            idempotency_key=idempotency_key,
            client_secret=self._secrets.new(),
            amount=Money(amount),
            now=self._clock.now(),
            ttl=self._ttl,
        )
        async with self._uow:
            if await self._payments.add_if_absent(payment):
                return CreatedPaymentView(payment=PaymentView.of(payment), replayed=False)
            stored = await self._payments.get_by_idempotency_key(merchant.id, idempotency_key)
        if stored is None:
            # ON CONFLICT yielded to a row the next statement cannot find: rows are never deleted, so this is a defect.
            msg = f"payment of idempotency key {idempotency_key!r} conflicted but is not stored"
            raise RuntimeError(msg)
        if (stored.amount, stored.merchant_reference) != (payment.amount, payment.merchant_reference):
            raise IdempotencyKeyReusedError(extra={"idempotency_key": idempotency_key})
        return CreatedPaymentView(payment=PaymentView.of(stored), replayed=True)


class ConfirmPayment:
    """Public: the browser pays by the payment's id and its client secret, with a test card."""

    def __init__(
        self, *, uow: UnitOfWork, payments: PaymentRepository, events: EventLog, plan: PlanDeliveries, clock: Clock
    ) -> None:
        self._uow = uow
        self._payments = payments
        self._events = events
        self._plan = plan
        self._clock = clock

    async def __call__(self, *, payment_id: uuid.UUID, client_secret: str, card_number: str) -> PaymentView:
        async with self._uow:
            payment = await self._payments.get(payment_id, for_update=True)
            # A wrong secret reads as a missing payment: the public call is no oracle of which ids exist.
            if payment is None or not hmac.compare_digest(payment.client_secret.encode(), client_secret.encode()):
                raise PaymentNotFoundError(extra={"payment_id": str(payment_id)})
            now = self._clock.now()
            payment.confirm(card_number=card_number, now=now)
            await self._payments.save(payment)
            recorded = payment.pull_events()
            await self._events.append(recorded)
            await self._plan(recorded, now)
        return PaymentView.of(payment)
