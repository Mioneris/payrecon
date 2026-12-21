"""Payment aggregate: the amount a merchant asks for and its status machine (D-0010)."""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Self

from kit.domain import AggregateRoot
from paymock.domain.card import FailureCode, failure_of, last4
from paymock.domain.errors import PaymentExpiredError, PaymentNotDueError, PaymentStatusConflictError
from paymock.domain.events import PaymentEvent, PaymentExpired, PaymentFailed, PaymentSucceeded
from paymock.domain.money import Money


class PaymentStatus(StrEnum):
    REQUIRES_PAYMENT = "requires_payment"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"


TRANSITIONS: Mapping[PaymentStatus, frozenset[PaymentStatus]] = {
    PaymentStatus.REQUIRES_PAYMENT: frozenset({PaymentStatus.SUCCEEDED, PaymentStatus.FAILED, PaymentStatus.EXPIRED}),
}
"""Every allowed move; a status absent from the keys is final."""


@dataclass(kw_only=True)
class Payment(AggregateRoot[uuid.UUID]):
    """A merchant's payment, paid once by a test card or expired.

    Methods take ``now`` from the caller (the ``Clock`` port in the use case), so the aggregate never reads the
    system clock. A declined card is an outcome, not an error: the payment becomes ``failed`` and records it.
    """

    merchant_id: uuid.UUID
    merchant_reference: str
    idempotency_key: str
    client_secret: str
    amount: Money
    status: PaymentStatus
    card_last4: str | None
    failure_code: FailureCode | None
    expires_at: datetime
    created_at: datetime
    updated_at: datetime

    @classmethod
    def create(  # noqa: PLR0913 - every field a new payment starts with, all keyword-only
        cls,
        *,
        payment_id: uuid.UUID,
        merchant_id: uuid.UUID,
        merchant_reference: str,
        idempotency_key: str,
        client_secret: str,
        amount: Money,
        now: datetime,
        ttl: timedelta,
    ) -> Self:
        return cls(
            id=payment_id,
            merchant_id=merchant_id,
            merchant_reference=merchant_reference,
            idempotency_key=idempotency_key,
            client_secret=client_secret,
            amount=amount,
            status=PaymentStatus.REQUIRES_PAYMENT,
            card_last4=None,
            failure_code=None,
            expires_at=now + ttl,
            created_at=now,
            updated_at=now,
        )

    def confirm(self, *, card_number: str, now: datetime) -> None:
        """Pay with a test card. Checked in order: the deadline (inclusive), the status, the card.

        An expired payment answers its deadline, not a status conflict: past the deadline the answer must not depend
        on whether the expiry reconciliation has already run.
        """
        if self.status is PaymentStatus.EXPIRED or (
            self.status is PaymentStatus.REQUIRES_PAYMENT and now >= self.expires_at
        ):
            raise PaymentExpiredError(extra={"expires_at": self.expires_at.isoformat()})
        self._require(PaymentStatus.REQUIRES_PAYMENT)
        failure = failure_of(card_number)
        if failure is None:
            self._move(PaymentStatus.SUCCEEDED, now, PaymentSucceeded)
        else:
            self._move(PaymentStatus.FAILED, now, PaymentFailed)
        self.card_last4 = last4(card_number)
        self.failure_code = failure

    def expire(self, *, now: datetime) -> None:
        """Expire an unpaid payment at its deadline. A settled payment is left as it is: the timer may come late."""
        if self.status is not PaymentStatus.REQUIRES_PAYMENT:
            return
        if now < self.expires_at:
            raise PaymentNotDueError(extra={"expires_at": self.expires_at.isoformat()})
        self._move(PaymentStatus.EXPIRED, now, PaymentExpired)

    def _require(self, status: PaymentStatus) -> None:
        if self.status is not status:
            raise PaymentStatusConflictError(extra={"status": self.status.value})

    def _move(self, target: PaymentStatus, now: datetime, event: Callable[..., PaymentEvent]) -> None:
        if target not in TRANSITIONS.get(self.status, frozenset()):
            raise PaymentStatusConflictError(extra={"status": self.status.value})
        self.status = target
        self.updated_at = now
        self._record(event(payment_id=self.id, occurred_at=now))
