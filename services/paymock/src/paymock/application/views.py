"""What clients read: plain data, built from the domain or straight from the read side."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Self

from paymock.domain.card import FailureCode
from paymock.domain.deliveries import DeliveryFailure, DeliveryStatus, DeliveryTrigger, WebhookDelivery
from paymock.domain.events import EventType
from paymock.domain.faults import FaultMode, FaultRule
from paymock.domain.money import CURRENCY
from paymock.domain.payment import Payment, PaymentStatus


@dataclass(frozen=True, slots=True)
class Merchant:
    """The merchant a server call acts for: one, from the configuration (B14)."""

    id: uuid.UUID


@dataclass(frozen=True, slots=True)
class PaymentView:
    id: uuid.UUID
    merchant_reference: str
    amount: Decimal
    status: PaymentStatus
    client_secret: str
    card_last4: str | None
    failure_code: FailureCode | None
    expires_at: datetime
    created_at: datetime
    updated_at: datetime
    currency: str = CURRENCY

    @classmethod
    def of(cls, payment: Payment) -> Self:
        return cls(
            id=payment.id,
            merchant_reference=payment.merchant_reference,
            amount=payment.amount.amount,
            status=payment.status,
            client_secret=payment.client_secret,
            card_last4=payment.card_last4,
            failure_code=payment.failure_code,
            expires_at=payment.expires_at,
            created_at=payment.created_at,
            updated_at=payment.updated_at,
        )


@dataclass(frozen=True, slots=True)
class CreatedPaymentView:
    """The payment a create answers with; ``replayed`` — the key had created it before, nothing was written."""

    payment: PaymentView
    replayed: bool


@dataclass(frozen=True, slots=True)
class EventView:
    """A row of the event feed with its payment as it is now: one event per payment, so that is the state after it."""

    id: uuid.UUID
    type: EventType
    seq: int
    created_at: datetime
    payment: PaymentView


@dataclass(frozen=True, slots=True)
class FaultRuleView:
    id: uuid.UUID
    mode: FaultMode
    delay_s: int | None
    remaining: int | None
    event_type: EventType | None
    payment_id: uuid.UUID | None
    created_at: datetime

    @classmethod
    def of(cls, rule: FaultRule) -> Self:
        return cls(
            id=rule.id,
            mode=rule.mode,
            delay_s=rule.delay_s,
            remaining=rule.remaining,
            event_type=rule.event_type,
            payment_id=rule.payment_id,
            created_at=rule.created_at,
        )


@dataclass(frozen=True, slots=True)
class DeliveryView:
    """A delivery with the event it sends: the journal of the panel."""

    id: uuid.UUID
    event_id: uuid.UUID
    event_type: EventType
    payment_id: uuid.UUID
    trigger: DeliveryTrigger
    status: DeliveryStatus
    attempt: int
    response_code: int | None
    last_failure: DeliveryFailure | None
    fault: FaultMode | None
    next_attempt_at: datetime | None
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, delivery: WebhookDelivery, *, event_type: EventType, payment_id: uuid.UUID) -> Self:
        return cls(
            id=delivery.id,
            event_id=delivery.event_id,
            event_type=event_type,
            payment_id=payment_id,
            trigger=delivery.trigger,
            status=delivery.status,
            attempt=delivery.attempt,
            response_code=delivery.response_code,
            last_failure=delivery.last_failure,
            fault=delivery.fault,
            next_attempt_at=delivery.next_attempt_at,
            delivered_at=delivery.delivered_at,
            created_at=delivery.created_at,
            updated_at=delivery.updated_at,
        )


@dataclass(frozen=True, slots=True)
class ClaimedDelivery:
    """A due delivery the dispatcher leased: the worker sends attempt ``attempt + 1`` of it."""

    id: uuid.UUID
    attempt: int
