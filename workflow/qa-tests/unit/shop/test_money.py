"""Money of the shop domain (R11): exact USD amount to the cent, refused instead of rounded.

S1: written before `shop.domain.money` exists, so this file is not in the red record (a missing module is a
collection error, not a red); `make mutate` over `shop/domain/*.py` proves it can fail.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kit.errors import ValidationFailedError
from shop.domain.errors import AmountInvalidError
from shop.domain.money import CURRENCY, Money

MAX_AMOUNT = Decimal("9999999999999999.99")


def test_c1_currency_is_usd():
    assert CURRENCY == "USD"


@pytest.mark.parametrize(
    "raw",
    ["0", "0.00", "0.01", "80", "80.00", "120.5", "120.50", "9999999999999999.99"],
)
def test_c2_storable_amount_is_kept_exactly(raw):
    money = Money(Decimal(raw))
    assert money.amount == Decimal(raw)
    assert money.amount.as_tuple().exponent == -2, f"{raw} must be held with two places, got {money.amount!r}"


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param("-0.01", id="negative"),
        pytest.param("-80.00", id="negative_whole"),
        pytest.param("0.001", id="third_place"),
        pytest.param("80.005", id="third_place_half"),
        pytest.param("80.009", id="third_place_up"),
        pytest.param("NaN", id="nan"),
        pytest.param("sNaN", id="signalling_nan"),
        pytest.param("Infinity", id="infinity"),
        pytest.param("10000000000000000.00", id="above_max"),
        pytest.param("9999999999999999.991", id="max_plus_third_place"),
    ],
)
def test_c3_unstorable_amount_is_refused_not_rounded(raw):
    with pytest.raises(AmountInvalidError) as refused:
        Money(Decimal(raw))
    assert refused.value.code == "amount_invalid"
    assert isinstance(refused.value, ValidationFailedError)


@given(st.decimals(min_value=Decimal(0), max_value=MAX_AMOUNT, places=2, allow_nan=False, allow_infinity=False))
def test_c4_every_cent_amount_round_trips(amount):
    assert Money(amount).amount == amount


# Bounded to the storable range: beyond it c3 (`above_max`) refuses already, and an unbounded decimal outgrows the
# context precision (28 digits) — the filter's own quantize then raises InvalidOperation before Money is called.
@given(
    st.decimals(min_value=-MAX_AMOUNT, max_value=MAX_AMOUNT, allow_nan=False, allow_infinity=False, places=3).filter(
        lambda d: d != d.quantize(Decimal("0.01"))
    )
)
def test_c5_any_third_decimal_is_refused(amount):
    with pytest.raises(AmountInvalidError):
        Money(amount)


@pytest.mark.parametrize("raw", ["-0.01", "0.001", "NaN", "10000000000000000.00"])
def test_c6_refusal_names_the_amount_as_given(raw):
    """S3: the refusal carries the rejected amount verbatim in `extra.amount` — the client sees what was wrong."""
    with pytest.raises(AmountInvalidError) as refused:
        Money(Decimal(raw))
    assert dict(refused.value.extra) == {"amount": raw}


# ---------------------------------------------------------------- arithmetic and comparison (R10 of
# scratchpad-ledger-order-payment; S1: Money exists, so these are red in their bodies — no operator yet)


def test_c7_zero_is_no_money():
    assert Money.zero() == Money(Decimal("0.00"))


@pytest.mark.parametrize(
    ("left", "right", "total"),
    [("100.00", "0.01", "100.01"), ("0.00", "0.00", "0.00"), ("79.99", "0.01", "80.00"), ("120.50", "15.00", "135.50")],
)
def test_c8_sum_is_exact(left, right, total):
    assert Money(Decimal(left)) + Money(Decimal(right)) == Money(Decimal(total))


@pytest.mark.parametrize(
    ("left", "right", "difference"),
    [("100.00", "80.00", "20.00"), ("80.00", "80.00", "0.00"), ("200.00", "0.01", "199.99")],
)
def test_c9_difference_is_exact(left, right, difference):
    assert Money(Decimal(left)) - Money(Decimal(right)) == Money(Decimal(difference))


@pytest.mark.parametrize(("left", "right"), [("79.99", "80.00"), ("0.00", "0.01")])
def test_c10_difference_below_zero_is_refused(left, right):
    """R10: money never goes negative — the result is refused as an amount, not clamped to zero."""
    with pytest.raises(AmountInvalidError) as refused:
        Money(Decimal(left)) - Money(Decimal(right))
    assert refused.value.code == "amount_invalid"


def test_c11_sum_above_the_storable_maximum_is_refused():
    with pytest.raises(AmountInvalidError):
        Money(MAX_AMOUNT) + Money(Decimal("0.01"))


@pytest.mark.parametrize(
    ("left", "right", "less", "less_or_equal"),
    [
        pytest.param("79.99", "80.00", True, True, id="less"),
        pytest.param("80.00", "80.00", False, True, id="equal"),
        pytest.param("80.01", "80.00", False, False, id="greater"),
    ],
)
def test_c12_comparison_is_by_amount(left, right, less, less_or_equal):
    lhs, rhs = Money(Decimal(left)), Money(Decimal(right))
    assert (lhs < rhs) is less
    assert (lhs <= rhs) is less_or_equal


CENTS = st.decimals(min_value=Decimal(0), max_value=MAX_AMOUNT / 2, places=2, allow_nan=False, allow_infinity=False)


@given(CENTS, CENTS)
def test_c13_subtraction_undoes_addition_and_refuses_exactly_below_zero(left, right):
    lhs, rhs = Money(left), Money(right)
    assert (lhs + rhs) - rhs == lhs
    if right <= left:
        assert (lhs - rhs) + rhs == lhs
        assert rhs <= lhs
    else:
        assert lhs < rhs
        with pytest.raises(AmountInvalidError):
            lhs - rhs
