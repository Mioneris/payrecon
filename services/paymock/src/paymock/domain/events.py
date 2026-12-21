"""Events of a payment: one per payment, when it leaves ``requires_payment``. Each names the payment only."""

import uuid
from dataclasses import dataclass

from kit.domain import DomainEvent


@dataclass(frozen=True, kw_only=True)
class PaymentEvent(DomainEvent):
    payment_id: uuid.UUID


@dataclass(frozen=True, kw_only=True)
class PaymentSucceeded(PaymentEvent):
    """The test card paid the payment."""


@dataclass(frozen=True, kw_only=True)
class PaymentFailed(PaymentEvent):
    """The test card declined; the payment is final, ``failure_code`` says why."""


@dataclass(frozen=True, kw_only=True)
class PaymentExpired(PaymentEvent):
    """Nobody paid before the deadline."""
