"""Money of paymock (M13 of scratchpad-paymock-payments § Design): a USD amount to the cent, above zero, no more
than storage holds; refused, never rounded. The semantics of shop's Money with zero excluded (a payment of nothing
is no payment); shop is not imported (pyproject import-linter).

Named apart from qa/unit/shop/test_money.py: test file names are unique across qa/ (rulebook/writing.md § Kit).
S1: written before `paymock.domain.money` exists, so this file is not in the red record; `make mutate` proves it.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kit.errors import ValidationFailedError
from paymock.domain.errors import AmountInvalidError
from paymock.domain.money import Money

MAX_AMOUNT = Decimal("9999999999999999.99")


@pytest.mark.parametrize("raw", ["0.01", "12.5", "12.50", "80", "9999999999999999.99"])
def test_c1_payable_amount_is_kept_exactly_with_two_places(raw):
    money = Money(Decimal(raw))
    assert money.amount == Decimal(raw)
    assert money.amount.as_tuple().exponent == -2, f"{raw} must be held with two places, got {money.amount!r}"


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param("0", id="zero"),
        pytest.param("0.00", id="zero_cents"),
        pytest.param("-0.01", id="negative"),
        pytest.param("0.001", id="third_place"),
        pytest.param("12.505", id="third_place_half"),
        pytest.param("10000000000000000.00", id="max_plus_cent"),
        pytest.param("9999999999999999.991", id="max_plus_third_place"),
        pytest.param("NaN", id="nan"),
        pytest.param("Infinity", id="infinity"),
    ],
)
def test_c2_unpayable_amount_is_amount_invalid_not_rounded(raw):
    with pytest.raises(AmountInvalidError) as refused:
        Money(Decimal(raw))
    assert refused.value.code == "amount_invalid"
    assert isinstance(refused.value, ValidationFailedError)


@given(st.decimals(min_value=Decimal("0.01"), max_value=MAX_AMOUNT, places=2, allow_nan=False, allow_infinity=False))
def test_c3_every_cent_amount_round_trips(amount):
    assert Money(amount).amount == amount
