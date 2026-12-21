"""Money: an exact amount of US dollars with cents, above zero.

The semantics of the shop's ``Money`` with zero excluded — a payment of nothing is no payment. The shop is not
imported: services are independent (import-linter).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from paymock.domain.errors import AmountInvalidError

CURRENCY: Final = "USD"
# The smallest coin: amounts are kept to whole cents.
CENT: Final = Decimal("0.01")
MAX_AMOUNT: Final = Decimal("9999999999999999.99")
"""The largest value of ``numeric(18, 2)``, where amounts are stored: anything beyond would fail at write time."""


@dataclass(frozen=True, slots=True)
class Money:
    """Positive amount with exactly two decimal places.

    Construction refuses anything that cannot be paid and stored as is — zero or less, a third decimal place, NaN or an
    amount above ``MAX_AMOUNT`` — instead of rounding it silently.
    """

    amount: Decimal

    def __post_init__(self) -> None:
        # ``is_finite`` goes first: comparing a signalling NaN raises instead of answering.
        payable = (
            self.amount.is_finite() and 0 < self.amount <= MAX_AMOUNT and self.amount.quantize(CENT) == self.amount
        )
        if not payable:
            raise AmountInvalidError(extra={"amount": str(self.amount)})
        object.__setattr__(self, "amount", self.amount.quantize(CENT))
