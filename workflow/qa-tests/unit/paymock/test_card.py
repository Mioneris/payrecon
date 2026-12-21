"""Test cards of paymock (M5, M6, M10 of scratchpad-paymock-payments § Design; table — docs.stripe.com/testing):
each known number has its outcome, any other number is refused naming only its last four digits.

Checked through `Payment.confirm`, the only way a card reaches the domain. S1: written before `paymock.domain`
exists, so this file is not in the red record; `make mutate` over `paymock/domain/*.py` proves it can fail.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from kit.errors import RuleViolationError
from paymock.domain.errors import CardNotSupportedError
from paymock.domain.money import Money
from paymock.domain.payment import Payment

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _created() -> Payment:
    return Payment.create(
        payment_id=uuid.uuid4(),
        merchant_id=uuid.uuid4(),
        merchant_reference="order-42",
        idempotency_key="key-42",
        client_secret="<client-secret>",
        amount=Money(Decimal("12.50")),
        now=NOW,
        ttl=timedelta(minutes=30),
    )


@pytest.mark.parametrize(
    ("number", "status", "failure_code"),
    [
        pytest.param("4242424242424242", "succeeded", None, id="success"),
        pytest.param("4000000000000002", "failed", "card_declined", id="declined"),
        pytest.param("4000000000009995", "failed", "insufficient_funds", id="insufficient_funds"),
    ],
)
def test_c1_known_card_decides_the_outcome(number, status, failure_code):
    payment = _created()

    payment.confirm(card_number=number, now=NOW)

    assert str(payment.status) == status
    assert payment.card_last4 == number[-4:]
    assert payment.failure_code == failure_code


@pytest.mark.parametrize(
    "number",
    [
        pytest.param("4111111111111111", id="other_visa"),
        pytest.param("4242424242424241", id="near_success"),
        pytest.param("424242424242", id="success_prefix"),
        pytest.param("42424242424242424", id="success_longer"),
        pytest.param("4000000000000003", id="near_declined"),
    ],
)
def test_c2_unknown_card_is_card_not_supported_naming_only_last4(number):
    """M10: refused as a business rule, `extra` carries the last four digits and nothing else; the full number is in
    neither the message nor `extra`; the payment is untouched."""
    payment = _created()

    with pytest.raises(CardNotSupportedError) as refused:
        payment.confirm(card_number=number, now=NOW)

    assert refused.value.code == "card_not_supported"
    assert isinstance(refused.value, RuleViolationError)
    assert refused.value.extra == {"last4": number[-4:]}
    assert number not in str(refused.value)
    assert (str(payment.status), payment.card_last4, payment.failure_code) == ("requires_payment", None, None)
    assert payment.pull_events() == []
