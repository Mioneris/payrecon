"""Money: an exact amount of US dollars with cents."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Self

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

    @classmethod
    def zero(cls) -> Self:
        return cls(Decimal(0))

    # Arithmetic goes through the constructor, so a result that cannot be stored is refused like any other amount:
    # a sum above ``MAX_AMOUNT`` or a difference below zero is ``AmountInvalidError``, never clamped. The domain checks
    # the balance before it subtracts; the refusal here is the safety net, not the rule.
    def __add__(self, other: Self) -> Self:
        return type(self)(self.amount + other.amount)

    def __sub__(self, other: Self) -> Self:
        return type(self)(self.amount - other.amount)

    def __lt__(self, other: Self) -> bool:
        return self.amount < other.amount

    def __le__(self, other: Self) -> bool:
        return self.amount <= other.amount
