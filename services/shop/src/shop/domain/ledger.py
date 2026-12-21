"""Ledger: the append-only record of every change of a balance; the balance is the sum of its entries."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from shop.domain.errors import LedgerEntryInvalidError
from shop.domain.money import Money


class LedgerEntryKind(StrEnum):
    ORDER_DEBIT = "order_debit"
    TOPUP_CREDIT = "topup_credit"


@dataclass(frozen=True, slots=True, kw_only=True)
class LedgerEntry:
    """One change of one account's balance: an order paid from it or a top-up credited to it.

    ``amount`` is how much moved, always above zero; ``delta`` adds the sign the kind gives it, and is the one place the
    sign is decided (D-0015): the store and the API keep the signed value. ``balance_after`` is the balance this entry
    leaves, so the last entry of an account names its balance. The reference is exactly the one the kind names — the
    order a debit pays, the top-up a credit brings — and is the key that makes each of them land once.
    """

    id: uuid.UUID
    account_id: uuid.UUID
    kind: LedgerEntryKind
    amount: Money
    balance_after: Money
    order_id: uuid.UUID | None
    top_up_id: uuid.UUID | None
    created_at: datetime

    def __post_init__(self) -> None:
        debit = self.kind is LedgerEntryKind.ORDER_DEBIT
        references_its_kind = (self.order_id is not None) == debit and (self.top_up_id is not None) != debit
        if not references_its_kind or self.amount == Money.zero():
            raise LedgerEntryInvalidError(
                extra={
                    "kind": self.kind.value,
                    "order_id": str(self.order_id) if self.order_id else None,
                    "top_up_id": str(self.top_up_id) if self.top_up_id else None,
                }
            )

    @property
    def delta(self) -> Decimal:
        """The change of the balance, signed: a debit lowers it, a credit raises it."""
        if self.kind is LedgerEntryKind.ORDER_DEBIT:
            return -self.amount.amount
        return self.amount.amount
