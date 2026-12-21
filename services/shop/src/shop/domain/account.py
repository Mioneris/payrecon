"""Account: a customer's balance, changed only by the ledger entries it writes."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from kit.domain import Entity
from shop.domain.errors import InsufficientFundsError
from shop.domain.ledger import LedgerEntry, LedgerEntryKind
from shop.domain.money import Money


@dataclass(kw_only=True)
class Account(Entity[uuid.UUID]):
    """One customer's money in the shop.

    Every change of ``balance`` comes with the entry that records it, built here, so the balance stays the sum of the
    entries (I1). ``Money`` never goes below zero, and ``debit`` refuses before it changes anything, so a refused
    payment leaves the account as it was (I3). Concurrent changes are serialized by the row lock the repository takes
    when it loads the account for update: there are no events, hence an entity and not an aggregate root with a version.
    """

    customer_id: uuid.UUID
    balance: Money

    def debit(self, amount: Money, *, order_id: uuid.UUID, entry_id: uuid.UUID, now: datetime) -> LedgerEntry:
        """Pay ``amount`` for the order from the balance; ``InsufficientFundsError`` if it does not cover it."""
        if self.balance < amount:
            raise InsufficientFundsError(
                extra={"order_id": str(order_id), "amount": str(amount.amount), "balance": str(self.balance.amount)}
            )
        entry = LedgerEntry(
            id=entry_id,
            account_id=self.id,
            kind=LedgerEntryKind.ORDER_DEBIT,
            amount=amount,
            balance_after=self.balance - amount,
            order_id=order_id,
            top_up_id=None,
            created_at=now,
        )
        self.balance = entry.balance_after
        return entry

    def credit(self, amount: Money, *, top_up_id: uuid.UUID, entry_id: uuid.UUID, now: datetime) -> LedgerEntry:
        """Add a top-up of ``amount`` to the balance."""
        entry = LedgerEntry(
            id=entry_id,
            account_id=self.id,
            kind=LedgerEntryKind.TOPUP_CREDIT,
            amount=amount,
            balance_after=self.balance + amount,
            order_id=None,
            top_up_id=top_up_id,
            created_at=now,
        )
        self.balance = entry.balance_after
        return entry
