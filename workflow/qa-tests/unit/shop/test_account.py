"""Account of the shop domain (R3, R10 of scratchpad-ledger-order-payment § Design): the balance changes only through
an entry, never below zero; a refused debit leaves the balance as it was.

S1: written before `shop.domain.account` exists, so this file is not in the red record (a missing module is a
collection error, not a red); `make mutate` over `shop/domain/account.py` proves it can fail.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kit.errors import RuleViolationError
from shop.domain.account import Account
from shop.domain.errors import InsufficientFundsError
from shop.domain.ledger import LedgerEntryKind
from shop.domain.money import MAX_AMOUNT, Money

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _account(balance: str | Decimal) -> Account:
    return Account(id=uuid.uuid4(), customer_id=uuid.uuid4(), balance=Money(Decimal(balance)))


@pytest.mark.parametrize(
    ("balance", "amount", "after"),
    [
        pytest.param("100.00", "80.00", "20.00", id="enough"),
        pytest.param("80.00", "80.00", "0.00", id="exactly"),
    ],
)
def test_c1_debit_lowers_the_balance_and_returns_its_entry(balance, amount, after):
    """R1, R10: the balance drops by the amount; the entry is an order debit of it, with the balance after it."""
    account = _account(balance)
    order_id, entry_id = uuid.uuid4(), uuid.uuid4()

    entry = account.debit(Money(Decimal(amount)), order_id=order_id, entry_id=entry_id, now=NOW)

    assert account.balance == Money(Decimal(after))
    assert entry.id == entry_id
    assert entry.account_id == account.id
    assert entry.kind is LedgerEntryKind.ORDER_DEBIT
    assert entry.amount == Money(Decimal(amount))
    assert entry.delta == -Decimal(amount)
    assert entry.balance_after == Money(Decimal(after))
    assert entry.order_id == order_id
    assert entry.top_up_id is None
    assert entry.created_at == NOW


@pytest.mark.parametrize(
    ("balance", "amount"),
    [pytest.param("79.99", "80.00", id="a_cent_short"), pytest.param("0.00", "0.01", id="empty")],
)
def test_c2_debit_beyond_the_balance_is_refused_and_changes_nothing(balance, amount):
    """R3, R10: insufficient_funds before any change — the balance is as it was."""
    account = _account(balance)
    order_id = uuid.uuid4()

    with pytest.raises(InsufficientFundsError) as refused:
        account.debit(Money(Decimal(amount)), order_id=order_id, entry_id=uuid.uuid4(), now=NOW)

    assert refused.value.code == "insufficient_funds"
    # The client reads why from `extra` (E1 of § Design): the order, what it costs, what the balance holds.
    assert refused.value.extra == {"order_id": str(order_id), "amount": amount, "balance": balance}
    assert isinstance(refused.value, RuleViolationError)
    assert account.balance == Money(Decimal(balance))


def test_c3_credit_raises_the_balance_and_returns_its_entry():
    """R10: a top-up credit — the balance grows by the amount; the entry carries the top-up and the balance after."""
    account = _account("20.00")
    top_up_id, entry_id = uuid.uuid4(), uuid.uuid4()

    entry = account.credit(Money(Decimal("100.00")), top_up_id=top_up_id, entry_id=entry_id, now=NOW)

    assert account.balance == Money(Decimal("120.00"))
    assert entry.id == entry_id
    assert entry.account_id == account.id
    assert entry.kind is LedgerEntryKind.TOPUP_CREDIT
    assert entry.delta == Decimal("100.00")
    assert entry.balance_after == Money(Decimal("120.00"))
    assert entry.top_up_id == top_up_id
    assert entry.order_id is None
    assert entry.created_at == NOW


CENTS = st.decimals(min_value=Decimal(0), max_value=MAX_AMOUNT / 2, places=2, allow_nan=False, allow_infinity=False)
POSITIVE_CENTS = st.decimals(
    min_value=Decimal("0.01"), max_value=MAX_AMOUNT / 2, places=2, allow_nan=False, allow_infinity=False
)


@given(CENTS, POSITIVE_CENTS)
def test_c4_debit_succeeds_exactly_when_the_balance_covers_it(balance, amount):
    """R10 (I1 in one account): balance after = balance - amount = entry.balance_after, or a refusal with no change."""
    account = _account(balance)
    if amount <= balance:
        entry = account.debit(Money(amount), order_id=uuid.uuid4(), entry_id=uuid.uuid4(), now=NOW)
        assert account.balance.amount == balance - amount
        assert entry.balance_after == account.balance
        assert balance + entry.delta == account.balance.amount
    else:
        with pytest.raises(InsufficientFundsError):
            account.debit(Money(amount), order_id=uuid.uuid4(), entry_id=uuid.uuid4(), now=NOW)
        assert account.balance == Money(balance)


@given(CENTS, POSITIVE_CENTS)
def test_c5_credit_then_debit_of_the_same_amount_restores_the_balance(balance, amount):
    account = _account(balance)
    account.credit(Money(amount), top_up_id=uuid.uuid4(), entry_id=uuid.uuid4(), now=NOW)
    entry = account.debit(Money(amount), order_id=uuid.uuid4(), entry_id=uuid.uuid4(), now=NOW)
    assert account.balance == Money(balance)
    assert entry.balance_after == Money(balance)
