"""Top-up: money a customer brings onto the balance through the payment operator (D-0030 - D-0032).

A top-up is made ``created`` by the shop, becomes ``pending`` once the operator holds a payment for it, and ends
``succeeded``, ``failed`` or ``expired`` by what the operator reports. A final top-up never moves again: a late event
about it is an outcome the caller records (``late``), not an error.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final, Self

from kit.domain import Entity
from shop.domain.errors import TopUpAmountOutOfRangeError, TopUpCreditInvalidError
from shop.domain.money import CURRENCY, Money

# Limits of one top-up (D-0032, an assumption of the task): the demo scenarios and the seed's prices fit with room.
MIN_TOP_UP: Final = Money(Decimal("1.00"))
MAX_TOP_UP: Final = Money(Decimal("10000.00"))


class TopUpStatus(StrEnum):
    CREATED = "created"
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"


class CreditedVia(StrEnum):
    """Which channel credited the top-up: both run one path of code (I4), only this mark tells them apart."""

    WEBHOOK = "webhook"
    RECONCILIATION = "reconciliation"


TRANSITIONS: Final[Mapping[TopUpStatus, frozenset[TopUpStatus]]] = {
    TopUpStatus.CREATED: frozenset(
        {TopUpStatus.PENDING, TopUpStatus.SUCCEEDED, TopUpStatus.FAILED, TopUpStatus.EXPIRED}
    ),
    TopUpStatus.PENDING: frozenset({TopUpStatus.SUCCEEDED, TopUpStatus.FAILED, TopUpStatus.EXPIRED}),
}
"""Every allowed move; a status absent from the keys is final."""


@dataclass(kw_only=True)
class TopUp(Entity[uuid.UUID]):
    """One customer's top-up of one sum, made once per the customer's idempotency key.

    Moves answer whether they moved: ``False`` is a no-op the caller turns into an outcome (a repeat of its own step,
    an event after the end), so a final top-up is never credited twice. Concurrent moves are serialized by the row
    lock the repository takes; ``now`` comes from the caller's ``Clock``.
    """

    customer_id: uuid.UUID
    idempotency_key: str
    amount: Money
    status: TopUpStatus
    operator_payment_id: uuid.UUID | None
    credited_via: CreditedVia | None
    credited_at: datetime | None
    created_at: datetime
    updated_at: datetime
    recovered_by_run_id: uuid.UUID | None

    @classmethod
    def create(
        cls,
        *,
        id: uuid.UUID,  # noqa: A002 - the entity's own field name
        customer_id: uuid.UUID,
        idempotency_key: str,
        amount: Money,
        now: datetime,
    ) -> Self:
        """A new top-up of ``amount``; ``TopUpAmountOutOfRangeError`` outside the limits (both bounds pass)."""
        if not MIN_TOP_UP <= amount <= MAX_TOP_UP:
            raise TopUpAmountOutOfRangeError(
                extra={
                    "amount": str(amount.amount),
                    "min": str(MIN_TOP_UP.amount),
                    "max": str(MAX_TOP_UP.amount),
                }
            )
        return cls(
            id=id,
            customer_id=customer_id,
            idempotency_key=idempotency_key,
            amount=amount,
            status=TopUpStatus.CREATED,
            operator_payment_id=None,
            credited_via=None,
            credited_at=None,
            recovered_by_run_id=None,
            created_at=now,
            updated_at=now,
        )

    @property
    def is_final(self) -> bool:
        return self.status not in TRANSITIONS

    def mark_pending(self, *, payment_id: uuid.UUID, now: datetime) -> bool:
        """The operator holds ``payment_id`` for this top-up.

        Only from ``created``: a repeat of the step or the operator's answer after the end changes nothing.
        """
        if self.status is not TopUpStatus.CREATED:
            return False
        self.operator_payment_id = payment_id
        self._move(TopUpStatus.PENDING, now)
        return True

    def succeed(
        self,
        *,
        credited_via: CreditedVia,
        payment_id: uuid.UUID,
        now: datetime,
        run_id: uuid.UUID | None = None,
    ) -> bool:
        """The payment succeeded and its money is credited now, by ``credited_via``. The caller writes the entry.

        A credit of the reconciliation names its run (``run_id``), a webhook's names none: otherwise
        ``TopUpCreditInvalidError``, before anything moves. A final top-up answers ``False`` first: nothing would
        move either way, and the outcome ``late`` is the same for any caller.
        """
        if self.is_final:
            return False
        if (credited_via is CreditedVia.RECONCILIATION) != (run_id is not None):
            raise TopUpCreditInvalidError(extra={"credited_via": credited_via.value})
        if not self._close(TopUpStatus.SUCCEEDED, payment_id, now):
            return False
        self.credited_via = credited_via
        self.credited_at = now
        self.recovered_by_run_id = run_id
        return True

    def fail(self, *, payment_id: uuid.UUID | None, now: datetime) -> bool:
        """The payment failed, or the operator refused to make one (``payment_id`` empty): no money comes."""
        return self._close(TopUpStatus.FAILED, payment_id, now)

    def expire(self, *, payment_id: uuid.UUID, now: datetime) -> bool:
        """The payment was not paid in time: the top-up ends without money."""
        return self._close(TopUpStatus.EXPIRED, payment_id, now)

    def matches(self, amount: Decimal, currency: str) -> bool:
        """Whether an event's raw sum and currency are this top-up's: another sum is not ours to apply."""
        # ``is_finite`` first: comparing a signalling NaN raises instead of answering.
        return currency == CURRENCY and amount.is_finite() and amount == self.amount.amount

    def _close(self, target: TopUpStatus, payment_id: uuid.UUID | None, now: datetime) -> bool:
        # From ``created`` the operator's answer was lost before Tx2: the event names the payment the top-up lacks.
        if self.is_final:
            return False
        if self.operator_payment_id is None:
            self.operator_payment_id = payment_id
        self._move(target, now)
        return True

    def _move(self, target: TopUpStatus, now: datetime) -> None:
        # Callers check the start first (``created`` or not final), so every move here is one of ``TRANSITIONS``.
        self.status = target
        self.updated_at = now
