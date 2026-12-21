"""Top-up of the shop domain (scratchpad-top-up-webhook § Design «Домен»; D-0032): the limits of a sum, the statuses
and their moves, the check of an event's sum (R5, R14, R16, R18 on the domain's side).

Interface the tests call (§ Design «Домен», with the parameter names S1 fixed in the Decisions Log): every call goes by
keyword, so the order of parameters is the implementation's.
- `TopUp.create(id=, customer_id=, idempotency_key=, amount: Money, now=)` → status `created`, no payment, not credited;
- `mark_pending(payment_id=, now=) -> bool`;
- `succeed(credited_via=, payment_id=, now=) -> bool`, `fail(payment_id=, now=) -> bool`, `expire(payment_id=, now=)
  -> bool` — the event's payment id fills `operator_payment_id` of a top-up that has none yet;
- `matches(amount: Decimal, currency: str) -> bool` — the event's raw sum and currency.

S1: written before `shop.domain.top_up` exists, so this file is not in the red record (a missing module is a collection
error, not a red); `make mutate` over `shop/domain/top_up.py` proves it can fail (S3).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from shop.domain.top_up import MAX_TOP_UP, MIN_TOP_UP, CreditedVia, TopUp, TopUpStatus

from shop.domain.errors import TopUpAmountOutOfRangeError
from shop.domain.money import Money

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=1)
PAYMENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000f1")
FINAL = [TopUpStatus.SUCCEEDED, TopUpStatus.FAILED, TopUpStatus.EXPIRED]


def _top_up(amount: str = "25.50") -> TopUp:
    return TopUp.create(
        id=uuid.uuid4(), customer_id=uuid.uuid4(), idempotency_key="key-1", amount=Money(Decimal(amount)), now=NOW
    )


def _pending() -> TopUp:
    top_up = _top_up()
    assert top_up.mark_pending(payment_id=PAYMENT, now=NOW) is True
    return top_up


def _in(status: TopUpStatus) -> TopUp:
    """A top-up brought to `status` through the domain's own moves."""
    top_up = _pending()
    if status is TopUpStatus.SUCCEEDED:
        assert top_up.succeed(credited_via=CreditedVia.WEBHOOK, payment_id=PAYMENT, now=NOW) is True
    elif status is TopUpStatus.FAILED:
        assert top_up.fail(payment_id=PAYMENT, now=NOW) is True
    elif status is TopUpStatus.EXPIRED:
        assert top_up.expire(payment_id=PAYMENT, now=NOW) is True
    return top_up


def _state(top_up: TopUp) -> tuple[object, ...]:
    return (top_up.status, top_up.operator_payment_id, top_up.credited_via, top_up.credited_at)


# ---------------------------------------------------------------- the sets and the limits


def test_c1_status_and_channel_sets_are_frozen():
    """The values the revision freezes (`top_up_status`, `credited_via`)."""
    assert {status.value for status in TopUpStatus} == {"created", "pending", "succeeded", "failed", "expired"}
    assert {via.value for via in CreditedVia} == {"webhook", "reconciliation"}


def test_c2_limits_are_one_dollar_and_ten_thousand():
    """D-0032."""
    assert Money(Decimal("1.00")) == MIN_TOP_UP
    assert Money(Decimal("10000.00")) == MAX_TOP_UP


@pytest.mark.parametrize("amount", ["1.00", "1.01", "25.50", "9999.99", "10000.00"])
def test_c3_sum_within_the_limits_makes_a_created_top_up(amount):
    """R5: the bounds themselves pass; a new top-up is `created`, holds no payment and is not credited."""
    customer_id, top_up_id = uuid.uuid4(), uuid.uuid4()

    top_up = TopUp.create(
        id=top_up_id, customer_id=customer_id, idempotency_key="key-1", amount=Money(Decimal(amount)), now=NOW
    )

    assert (top_up.id, top_up.customer_id, top_up.idempotency_key) == (top_up_id, customer_id, "key-1")
    assert top_up.amount == Money(Decimal(amount))
    assert _state(top_up) == (TopUpStatus.CREATED, None, None, None)
    assert top_up.created_at == NOW


@pytest.mark.parametrize("amount", ["0.00", "0.01", "0.99", "10000.01", "123456.00"])
def test_c4_sum_outside_the_limits_is_refused_with_the_sum_and_limits(amount):
    """R5: `top_up_amount_out_of_range` naming the sum and both limits."""
    with pytest.raises(TopUpAmountOutOfRangeError) as refused:
        _top_up(amount)

    assert refused.value.code == "top_up_amount_out_of_range"
    assert refused.value.extra == {"amount": amount, "min": "1.00", "max": "10000.00"}


# ---------------------------------------------------------------- moves


def test_c5_mark_pending_holds_the_operators_payment():
    top_up = _top_up()

    assert top_up.mark_pending(payment_id=PAYMENT, now=LATER) is True

    assert _state(top_up) == (TopUpStatus.PENDING, PAYMENT, None, None)


@pytest.mark.parametrize("status", [TopUpStatus.PENDING, *FINAL], ids=str)
def test_c6_mark_pending_is_only_from_created(status):
    """A repeat of Tx2 or a late answer of the operator changes nothing: `False`, the top-up as it was."""
    top_up = _in(status)
    before = _state(top_up)

    assert top_up.mark_pending(payment_id=uuid.uuid4(), now=LATER) is False

    assert _state(top_up) == before


@pytest.mark.parametrize("start", ["created", "pending"])
def test_c7_succeed_credits_with_the_channel_and_moment(start):
    """R14, R16: `succeeded` from `created` or `pending`, with the channel and the moment; from `created` the event's
    payment id becomes the top-up's."""
    top_up = _top_up() if start == "created" else _pending()

    assert top_up.succeed(credited_via=CreditedVia.WEBHOOK, payment_id=PAYMENT, now=LATER) is True

    assert _state(top_up) == (TopUpStatus.SUCCEEDED, PAYMENT, CreditedVia.WEBHOOK, LATER)


@pytest.mark.parametrize(("move", "status"), [("fail", TopUpStatus.FAILED), ("expire", TopUpStatus.EXPIRED)])
@pytest.mark.parametrize("start", ["created", "pending"])
def test_c8_fail_and_expire_close_without_a_credit(start, move, status):
    """R16: `failed` / `expired` from `created` or `pending`, never credited; from `created` the payment id fills in."""
    top_up = _top_up() if start == "created" else _pending()

    assert getattr(top_up, move)(payment_id=PAYMENT, now=LATER) is True

    assert _state(top_up) == (status, PAYMENT, None, None)


@pytest.mark.parametrize("final", FINAL, ids=str)
@pytest.mark.parametrize("move", ["succeed", "fail", "expire"])
def test_c9_final_top_up_does_not_move(final, move):
    """R18: a final top-up answers every move `False` (the outcome `late`) and stays as it was — a second credit is
    impossible."""
    top_up = _in(final)
    before = _state(top_up)
    kwargs = {"credited_via": CreditedVia.RECONCILIATION} if move == "succeed" else {}

    assert getattr(top_up, move)(payment_id=uuid.uuid4(), now=LATER, **kwargs) is False

    assert _state(top_up) == before


# ---------------------------------------------------------------- the event's sum


@pytest.mark.parametrize(
    ("amount", "currency", "fits"),
    [
        pytest.param("25.50", "USD", True, id="same"),
        pytest.param("25.5", "USD", True, id="same_number_other_form"),
        pytest.param("25.49", "USD", False, id="a_cent_less"),
        pytest.param("25.51", "USD", False, id="a_cent_more"),
        pytest.param("25.50", "EUR", False, id="other_currency"),
    ],
)
def test_c10_event_fits_only_the_same_sum_and_currency(amount, currency, fits):
    """R17: the event's sum and currency must be the top-up's to apply; otherwise the event is `rejected`."""
    assert _top_up("25.50").matches(Decimal(amount), currency) is fits


@pytest.mark.parametrize("amount", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_c11_event_sum_that_is_not_a_number_does_not_fit_and_does_not_raise(amount):
    """S3 (`top_up.py:134`): a sum that is not a finite number does not fit — an answer, not an exception, so the
    caller records `rejected` instead of failing the request (comparing a signalling NaN raises)."""
    assert _top_up("25.50").matches(Decimal(amount), "USD") is False


MOVES = [
    pytest.param(lambda t, now: t.mark_pending(payment_id=PAYMENT, now=now), id="mark_pending"),
    pytest.param(lambda t, now: t.succeed(credited_via=CreditedVia.WEBHOOK, payment_id=PAYMENT, now=now), id="succeed"),
    pytest.param(lambda t, now: t.fail(payment_id=PAYMENT, now=now), id="fail"),
    pytest.param(lambda t, now: t.expire(payment_id=PAYMENT, now=now), id="expire"),
]


@pytest.mark.parametrize("move", MOVES)
def test_c12_a_move_stamps_its_moment_and_a_new_top_up_its_creation(move):
    """S3 (mutation: `updated_at` was not asserted): a new top-up is created and updated at its `now`; every move from
    `created` stamps `updated_at` with the move's `now` and leaves `created_at` as it was."""
    top_up = _top_up()
    assert (top_up.created_at, top_up.updated_at) == (NOW, NOW)

    assert move(top_up, LATER) is True

    assert (top_up.created_at, top_up.updated_at) == (NOW, LATER)
