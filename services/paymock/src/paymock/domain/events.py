"""Events of a payment: one per payment, when it leaves ``requires_payment``. Each names the payment only.

``type`` is the name of the fact in the event feed and in webhooks (``payment.succeeded``), the form of the
operator's API (D-0009).
"""

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar

from kit.domain import DomainEvent


class EventType(StrEnum):
    PAYMENT_SUCCEEDED = "payment.succeeded"
    PAYMENT_FAILED = "payment.failed"
    PAYMENT_EXPIRED = "payment.expired"


@dataclass(frozen=True, kw_only=True)
class PaymentEvent(DomainEvent):
    type: ClassVar[EventType]
    payment_id: uuid.UUID


@dataclass(frozen=True, kw_only=True)
class PaymentSucceeded(PaymentEvent):
    """The test card paid the payment."""

    type = EventType.PAYMENT_SUCCEEDED


@dataclass(frozen=True, kw_only=True)
class PaymentFailed(PaymentEvent):
    """The test card declined; the payment is final, ``failure_code`` says why."""

    type = EventType.PAYMENT_FAILED


@dataclass(frozen=True, kw_only=True)
class PaymentExpired(PaymentEvent):
    """Nobody paid before the deadline."""

    type = EventType.PAYMENT_EXPIRED
