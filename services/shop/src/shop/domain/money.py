"""Money: an exact amount of US dollars with cents."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from shop.domain.errors import AmountInvalidError

# The shop has one currency, so an amount carries no currency field until a second one appears.
CURRENCY: Final = "USD"
# The smallest coin: amounts are kept to whole cents.
CENT: Final = Decimal("0.01")
MAX_AMOUNT: Final = Decimal("9999999999999999.99")
"""The largest value of ``numeric(18, 2)``, where amounts are stored: anything beyond would fail at write time."""


@dataclass(frozen=True, slots=True)
class Money:
    """Non-negative amount with exactly two decimal places.

    Construction refuses anything that cannot be stored as is — a negative value, a third decimal place, NaN or an
    amount above ``MAX_AMOUNT`` — instead of rounding it silently: a lost cent is a bug nobody notices.
    """

    amount: Decimal

    def __post_init__(self) -> None:
        # ``is_finite`` goes first: comparing a signalling NaN raises instead of answering.
        storable = (
            self.amount.is_finite() and 0 <= self.amount <= MAX_AMOUNT and self.amount.quantize(CENT) == self.amount
        )
        if not storable:
            raise AmountInvalidError(extra={"amount": str(self.amount)})
        object.__setattr__(self, "amount", self.amount.quantize(CENT))
