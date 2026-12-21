"""Test cards: the number decides the outcome of a payment (numbers and codes — docs.stripe.com/testing).

Only the last four digits are kept or shown; the full number never leaves the confirmation that carries it.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Final

from paymock.domain.errors import CardNotSupportedError


class FailureCode(StrEnum):
    CARD_DECLINED = "card_declined"
    INSUFFICIENT_FUNDS = "insufficient_funds"


TEST_CARDS: Final[Mapping[str, FailureCode | None]] = {
    "4242424242424242": None,
    "4000000000000002": FailureCode.CARD_DECLINED,
    "4000000000009995": FailureCode.INSUFFICIENT_FUNDS,
}
"""Every accepted number and its failure; ``None`` — the payment succeeds."""


def last4(card_number: str) -> str:
    return card_number[-4:]


def failure_of(card_number: str) -> FailureCode | None:
    """The failure the card ends a payment with, ``None`` for success; a number outside the table is refused."""
    if card_number not in TEST_CARDS:
        raise CardNotSupportedError(extra={"last4": last4(card_number)})
    return TEST_CARDS[card_number]
