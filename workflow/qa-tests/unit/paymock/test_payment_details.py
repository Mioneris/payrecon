"""What the refusals of the paymock domain name and the moments a payment keeps (S3, pass over the code; mutants that
survived the S1 unit tests of scratchpad-paymock-payments).

- The `extra` of each refusal is exactly as § Design names it: `amount_invalid` {amount}, `payment_not_due`
  {expires_at} — clients and the expiry timer of 3.2 read them.
- A new payment's `created_at` and `updated_at` are its creation moment; a settlement moves `updated_at` to its own
  moment (M5: "в БД статус и `updated_at`").
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from paymock.domain.errors import AmountInvalidError, PaymentNotDueError
from paymock.domain.money import Money
from paymock.domain.payment import Payment

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
TTL = timedelta(minutes=30)
SUCCESS = "4242424242424242"
DECLINED = "4000000000000002"


def _created() -> Payment:
    arguments: dict[str, Any] = {
        "payment_id": uuid.uuid4(),
        "merchant_id": uuid.uuid4(),
        "merchant_reference": "order-42",
        "idempotency_key": "key-42",
        "client_secret": "<client-secret>",
        "amount": Money(Decimal("12.50")),
        "now": NOW,
        "ttl": TTL,
    }
    return Payment.create(**arguments)


@pytest.mark.parametrize("amount", ["0", "12.345", "-1.00"])
def test_c1_amount_invalid_names_the_refused_amount(amount):
    with pytest.raises(AmountInvalidError) as refused:
        Money(Decimal(amount))

    assert refused.value.extra == {"amount": amount}


def test_c2_payment_not_due_names_the_deadline():
    payment = _created()

    with pytest.raises(PaymentNotDueError) as refused:
        payment.expire(now=NOW)

    assert refused.value.extra == {"expires_at": (NOW + TTL).isoformat()}
    assert str(payment.status) == "requires_payment"
    assert payment.pull_events() == []


def test_c3_new_payment_is_created_and_updated_at_its_creation():
    payment = _created()

    assert (payment.created_at, payment.updated_at) == (NOW, NOW)


@pytest.mark.parametrize(
    ("command", "after"),
    [
        pytest.param("confirm_success", TTL / 2, id="succeeded"),
        pytest.param("confirm_declined", TTL / 2, id="failed"),
        pytest.param("expire", TTL, id="expired"),
    ],
)
def test_c4_settlement_moves_updated_at_and_keeps_created_at(command, after):
    payment = _created()
    at = NOW + after

    if command == "expire":
        payment.expire(now=at)
    else:
        payment.confirm(card_number=SUCCESS if command == "confirm_success" else DECLINED, now=at)

    assert (payment.created_at, payment.updated_at) == (NOW, at)
