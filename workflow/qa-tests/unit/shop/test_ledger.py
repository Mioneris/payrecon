"""Ledger entry of the shop domain (R10 of scratchpad-ledger-order-payment § Design and Decisions Log).

An entry is one change of a balance: an order debit or a top-up credit, with exactly the reference of its kind and a
positive amount; `delta` is the one place the sign is decided (D-0015). The refusal is `LedgerEntryInvalidError`
(owner's choice in S1, 2026-12-21).

S1: written before `shop.domain.ledger` exists, so this file is not in the red record (a missing module is a
collection error, not a red); `make mutate` over `shop/domain/ledger.py` proves it can fail.
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from kit.errors import ValidationFailedError
from shop.domain.errors import LedgerEntryInvalidError
from shop.domain.ledger import LedgerEntry, LedgerEntryKind
from shop.domain.money import Money

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _entry(
    kind: LedgerEntryKind,
    *,
    amount: str = "80.00",
    balance_after: str = "20.00",
    order_id: uuid.UUID | None = None,
    top_up_id: uuid.UUID | None = None,
) -> LedgerEntry:
    return LedgerEntry(
        id=uuid.uuid4(),
        account_id=uuid.uuid4(),
        kind=kind,
        amount=Money(Decimal(amount)),
        balance_after=Money(Decimal(balance_after)),
        order_id=order_id,
        top_up_id=top_up_id,
        created_at=NOW,
    )


def test_c1_kind_set_is_order_debit_and_topup_credit():
    """R10: the set of kinds frozen in the revision (ck_ledger_entries_ledger_entry_kind)."""
    assert {kind.value for kind in LedgerEntryKind} == {"order_debit", "topup_credit"}
    assert LedgerEntryKind.ORDER_DEBIT == "order_debit"
    assert LedgerEntryKind.TOPUP_CREDIT == "topup_credit"


def test_c2_order_debit_lowers_the_balance_by_its_amount():
    order_id = uuid.uuid4()
    entry = _entry(LedgerEntryKind.ORDER_DEBIT, amount="80.00", balance_after="20.00", order_id=order_id)

    assert entry.delta == Decimal("-80.00")
    assert entry.amount == Money(Decimal("80.00"))
    assert entry.balance_after == Money(Decimal("20.00"))
    assert entry.order_id == order_id
    assert entry.top_up_id is None


def test_c3_topup_credit_raises_the_balance_by_its_amount():
    top_up_id = uuid.uuid4()
    entry = _entry(LedgerEntryKind.TOPUP_CREDIT, amount="100.00", balance_after="100.00", top_up_id=top_up_id)

    assert entry.delta == Decimal("100.00")
    assert entry.top_up_id == top_up_id
    assert entry.order_id is None


@pytest.mark.parametrize(
    ("kind", "with_order", "with_top_up"),
    [
        pytest.param(LedgerEntryKind.ORDER_DEBIT, False, True, id="debit_with_top_up"),
        pytest.param(LedgerEntryKind.ORDER_DEBIT, True, True, id="debit_with_both"),
        pytest.param(LedgerEntryKind.ORDER_DEBIT, False, False, id="debit_with_none"),
        pytest.param(LedgerEntryKind.TOPUP_CREDIT, True, False, id="credit_with_order"),
        pytest.param(LedgerEntryKind.TOPUP_CREDIT, True, True, id="credit_with_both"),
        pytest.param(LedgerEntryKind.TOPUP_CREDIT, False, False, id="credit_with_none"),
    ],
)
def test_c4_reference_must_be_one_and_of_the_kind(kind, with_order, with_top_up):
    """R10: exactly one reference, and the one the kind names (ck_ledger_entries_one_reference,
    ck_ledger_entries_reference_matches_kind in the domain before the database)."""
    order_id = uuid.uuid4() if with_order else None
    top_up_id = uuid.uuid4() if with_top_up else None
    with pytest.raises(LedgerEntryInvalidError) as refused:
        _entry(kind, order_id=order_id, top_up_id=top_up_id)
    assert refused.value.code == "ledger_entry_invalid"
    assert isinstance(refused.value, ValidationFailedError)
    assert refused.value.extra == {
        "kind": kind.value,
        "order_id": str(order_id) if order_id else None,
        "top_up_id": str(top_up_id) if top_up_id else None,
    }


@pytest.mark.parametrize(
    ("kind", "reference"),
    [
        pytest.param(LedgerEntryKind.ORDER_DEBIT, "order_id", id="debit"),
        pytest.param(LedgerEntryKind.TOPUP_CREDIT, "top_up_id", id="credit"),
    ],
)
def test_c5_zero_amount_is_refused(kind, reference):
    """R10: an entry that changes nothing is not an entry (ck_ledger_entries_amount_sign)."""
    reference_id = uuid.uuid4()
    with pytest.raises(LedgerEntryInvalidError) as refused:
        _entry(kind, amount="0.00", **{reference: reference_id})
    assert refused.value.code == "ledger_entry_invalid"
    assert refused.value.extra == {"kind": kind.value, "order_id": None, "top_up_id": None} | {
        reference: str(reference_id)
    }


def test_c6_entry_is_immutable():
    """The ledger is append-only: an entry never changes after it is written (Decisions Log, no trigger)."""
    entry = _entry(LedgerEntryKind.ORDER_DEBIT, order_id=uuid.uuid4())
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.amount = Money(Decimal("1.00"))  # type: ignore[misc]
