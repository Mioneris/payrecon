"""What clients read: plain data, built from the domain or straight from the read side."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Self

from paymock.domain.card import FailureCode
from paymock.domain.events import EventType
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
