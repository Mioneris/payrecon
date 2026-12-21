"""Payment aggregate of paymock (M13 of scratchpad-paymock-payments § Design): the status machine, the deadline,
the events of the outcomes.

S1: written before `paymock.domain` exists, so this file is not in the red record (a missing module is a collection
error, not a red); `make mutate` over `paymock/domain/*.py` proves it can fail.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from qa.kit.plugin import transition_matrix

from kit.errors import AppError, ConflictError
from paymock.domain.errors import PaymentExpiredError, PaymentStatusConflictError
from paymock.domain.events import PaymentExpired, PaymentFailed, PaymentSucceeded
from paymock.domain.money import Money
from paymock.domain.payment import TRANSITIONS, Payment

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
TTL = timedelta(minutes=30)
SUCCESS = "4242424242424242"
DECLINED = "4000000000000002"

STATES = ["requires_payment", "succeeded", "failed", "expired"]
COMMANDS = ["confirm_success", "confirm_declined", "expire_due"]
ALLOWED = {
    ("requires_payment", "confirm_success"): "succeeded",
    ("requires_payment", "confirm_declined"): "failed",
    ("requires_payment", "expire_due"): "expired",
}


def _created(**overrides: Any) -> Payment:
    arguments: dict[str, Any] = {
        "payment_id": uuid.uuid4(),
        "merchant_id": uuid.uuid4(),
        "merchant_reference": "order-42",
        "idempotency_key": "key-42",
        "client_secret": "<client-secret>",
        "amount": Money(Decimal("12.50")),
        "now": NOW,
        "ttl": TTL,
    } | overrides
    return Payment.create(**arguments)


def _in(state: str) -> Payment:
    payment = _created()
    if state == "succeeded":
        payment.confirm(card_number=SUCCESS, now=NOW)
    elif state == "failed":
        payment.confirm(card_number=DECLINED, now=NOW)
    elif state == "expired":
        payment.expire(now=payment.expires_at)
    payment.pull_events()
    return payment


def _snapshot(payment: Payment) -> tuple[Any, ...]:
    return (str(payment.status), payment.card_last4, payment.failure_code, payment.expires_at)


def test_c1_created_payment_awaits_payment_until_now_plus_ttl():
    """M1 in the domain: requires_payment, deadline now + ttl, no card, no failure, nothing recorded."""
    payment_id, merchant_id = uuid.uuid4(), uuid.uuid4()

    payment = _created(payment_id=payment_id, merchant_id=merchant_id)

    assert payment.id == payment_id
    assert payment.merchant_id == merchant_id
    assert (payment.merchant_reference, payment.idempotency_key, payment.client_secret) == (
        "order-42", "key-42", "<client-secret>",
    )
    assert payment.amount == Money(Decimal("12.50"))
    assert str(payment.status) == "requires_payment"
    assert payment.expires_at == NOW + TTL
    assert (payment.card_last4, payment.failure_code) == (None, None)
    assert payment.pull_events() == []


def test_c2_only_requires_payment_moves_and_only_to_an_outcome():
    """M13: requires_payment -> {succeeded, failed, expired}; the outcomes are final (absent from the keys)."""
    assert {str(state): {str(target) for target in targets} for state, targets in TRANSITIONS.items()} == {
        "requires_payment": {"succeeded", "failed", "expired"},
    }


@pytest.mark.parametrize(("state", "command", "target"), transition_matrix(STATES, COMMANDS, ALLOWED))
def test_c3_transition_matrix(state, command, target):
    """M13: every (status, command) cell. A refused confirm is a status conflict naming the status — except on an
    expired payment, which answers its deadline (W19 of scratchpad-paymock-webhooks: the code past the deadline must
    not depend on whether the expiry has run); expire on a settled payment does nothing (the timer may come late).
    A refused cell changes nothing and records nothing."""
    payment = _in(state)
    before = _snapshot(payment)

    def run() -> None:
        if command == "confirm_success":
            payment.confirm(card_number=SUCCESS, now=NOW)
        elif command == "confirm_declined":
            payment.confirm(card_number=DECLINED, now=NOW)
        else:
            payment.expire(now=payment.expires_at)

    if target is not None:
        run()
        assert str(payment.status) == target
        assert len(payment.pull_events()) == 1
    elif command == "expire_due":
        run()
        assert _snapshot(payment) == before
        assert payment.pull_events() == []
    else:
        with pytest.raises(AppError) as refused:
            run()
        assert isinstance(refused.value, ConflictError)
        if state == "expired":
            assert refused.value.code == "payment_expired", refused.value.code
            assert isinstance(refused.value, PaymentExpiredError)
            assert set(refused.value.extra) == {"expires_at"}
            assert datetime.fromisoformat(str(refused.value.extra["expires_at"])) == payment.expires_at
        else:
            assert refused.value.code == "payment_status_conflict", refused.value.code
            assert isinstance(refused.value, PaymentStatusConflictError)
            assert refused.value.extra == {"status": state}
        assert _snapshot(payment) == before
        assert payment.pull_events() == []


@pytest.mark.parametrize(
    ("number", "event", "status"),
    [
        pytest.param(SUCCESS, PaymentSucceeded, "succeeded", id="success"),
        pytest.param(DECLINED, PaymentFailed, "failed", id="declined"),
    ],
)
def test_c4_confirm_records_one_event_of_its_outcome(number, event, status):
    """M5, M6: the outcome is recorded once, for this payment, at the moment given."""
    payment = _created()
    later = NOW + timedelta(minutes=1)

    payment.confirm(card_number=number, now=later)

    assert str(payment.status) == status
    events = payment.pull_events()
    assert [type(e) for e in events] == [event]
    assert events[0].payment_id == payment.id
    assert events[0].occurred_at == later


def test_c5_confirm_at_the_deadline_is_payment_expired():
    """M13: the deadline is inclusive — at expires_at the payment can no longer be paid; nothing changes."""
    payment = _created()
    before = _snapshot(payment)

    with pytest.raises(PaymentExpiredError) as refused:
        payment.confirm(card_number=SUCCESS, now=NOW + TTL)

    assert refused.value.code == "payment_expired"
    assert isinstance(refused.value, ConflictError)
    assert datetime.fromisoformat(str(refused.value.extra["expires_at"])) == NOW + TTL
    assert _snapshot(payment) == before
    assert payment.pull_events() == []


def test_c6_confirm_just_before_the_deadline_settles():
    payment = _created()

    payment.confirm(card_number=SUCCESS, now=NOW + TTL - timedelta(microseconds=1))

    assert str(payment.status) == "succeeded"


def test_c7_status_is_checked_before_the_deadline():
    """M13: a settled payment past its deadline answers the status conflict, not the expiry."""
    payment = _in("succeeded")

    with pytest.raises(PaymentStatusConflictError):
        payment.confirm(card_number=SUCCESS, now=NOW + TTL + timedelta(hours=1))


def test_c8_expire_before_the_deadline_is_refused():
    """M13: expire before expires_at is refused; the payment still awaits payment, nothing is recorded."""
    payment = _created()
    before = _snapshot(payment)

    with pytest.raises(AppError):
        payment.expire(now=NOW + TTL - timedelta(microseconds=1))

    assert _snapshot(payment) == before
    assert payment.pull_events() == []


def test_c9_expire_at_the_deadline_records_payment_expired():
    """M13: at expires_at the payment expires with one PaymentExpired; no card, no failure."""
    payment = _created()

    payment.expire(now=NOW + TTL)

    assert str(payment.status) == "expired"
    assert (payment.card_last4, payment.failure_code) == (None, None)
    events = payment.pull_events()
    assert [type(e) for e in events] == [PaymentExpired]
    assert events[0].payment_id == payment.id
    assert events[0].occurred_at == NOW + TTL
