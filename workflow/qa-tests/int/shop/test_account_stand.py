"""The customer's account and its ledger as the client reads them (R6-R8 of scratchpad-ledger-order-payment § Design;
S1: written before the code).

The ledger is read the way the client reads it (GET /account/ledger) and set against the stand database: what the
list shows is what the account holds. Accounts are seeded by `shop.own_account` after `shop.no_account_yet`, so on a
stand without the feature each test fails on behaviour, not on a missing table.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB
from qa.kit.http import Api
from qa.support import shop


def _holder(api: Api, stand_db: StandDB, cleanup: Any, case: Any, balance: str) -> tuple[Api, uuid.UUID]:
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)
    shop.no_account_yet(client)
    return client, shop.own_account(stand_db, cleanup, customer, balance)


def _pay(client: Api, product_id: uuid.UUID) -> uuid.UUID:
    order_id = shop.place_order(client, product_id)["id"]
    a.status(client.post(shop.pay_path(order_id)), 200)
    return uuid.UUID(order_id)


def _entry_ids(stand_db: StandDB, account_id: uuid.UUID) -> list[str]:
    rows = stand_db.all("SELECT id FROM shop.ledger_entries WHERE account_id = %s ORDER BY id DESC", (account_id,))
    return [str(row["id"]) for row in rows]


# ---------------------------------------------------------------- R7: the balance


def test_c1_account_shows_the_balance_as_a_string(api, stand_db, cleanup, case):
    """R7, E2: currency and the balance with two places — nothing else."""
    client, _ = _holder(api, stand_db, cleanup, case, "100.00")

    assert a.status(client.get(shop.ACCOUNT), 200) == {"currency": "USD", "balance": "100.00"}


def test_c2_account_shows_the_balance_after_a_payment(api, stand_db, cleanup, case):
    """R7: after paying 80.00 out of 100.00 the client reads 20.00 — the value the account row holds."""
    client, account = _holder(api, stand_db, cleanup, case, "100.00")
    _pay(client, shop.HEADPHONES)

    body = a.status(client.get(shop.ACCOUNT), 200)
    assert body["balance"] == "20.00"
    a.money(stand_db.scalar("SELECT balance FROM shop.accounts WHERE id = %s", (account,)), body["balance"])


def test_c3_customer_without_account_is_account_not_found(api, stand_db, cleanup, case):
    """R6, E2: no account — account_not_found naming the customer."""
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    body = a.error(shop.as_customer(api, customer).get(shop.ACCOUNT), "not_found", code="account_not_found")
    assert a.field(body, "extra.customer_id") == str(customer)


# ---------------------------------------------------------------- R8: the ledger


def test_c4_ledger_lists_every_entry_newest_first_with_signed_amounts(api, stand_db, cleanup, case):
    """R8, E3: a top-up of 200.00, then 80.00 and 15.00 paid — three entries newest first, the debits negative,
    each with the balance after it and exactly the reference of its kind; the newest balance_after is the balance."""
    client, account = _holder(api, stand_db, cleanup, case, "200.00")
    headphones = _pay(client, shop.HEADPHONES)
    mug = _pay(client, shop.MUG)
    top_up_id = stand_db.scalar(
        "SELECT top_up_id FROM shop.ledger_entries WHERE account_id = %s AND kind = 'topup_credit'", (account,)
    )

    body = shop.page(client, shop.LEDGER, limit=100, offset=0)
    items = body["items"]
    assert body["total"] == 3

    for item in items:
        assert set(item) == shop.LEDGER_ENTRY_FIELDS, f"LedgerEntryOut fields: {item!r}"
        assert datetime.fromisoformat(item["created_at"]).tzinfo is not None, item
    assert [item["id"] for item in items] == _entry_ids(stand_db, account)
    assert [(i["kind"], i["amount"], i["balance_after"], i["order_id"], i["top_up_id"]) for i in items] == [
        ("order_debit", "-15.00", "105.00", str(mug), None),
        ("order_debit", "-80.00", "120.00", str(headphones), None),
        ("topup_credit", "200.00", "200.00", None, str(top_up_id)),
    ]

    balance = a.status(client.get(shop.ACCOUNT), 200)["balance"]
    assert items[0]["balance_after"] == balance
    a.money(sum(Decimal(item["amount"]) for item in items), balance)  # I1 as the client sees it


def test_c5_ledger_shows_only_own_entries(api, stand_db, cleanup, case):
    """R8: two customers who both paid — each list carries the entries of the reader's account and nothing else."""
    first, first_account = _holder(api, stand_db, cleanup, case, "100.00")
    second, second_account = _holder(api, stand_db, cleanup, case, "100.00")
    _pay(first, shop.HEADPHONES)
    _pay(second, shop.MUG)

    for client, account in ((first, first_account), (second, second_account)):
        listed = [item["id"] for item in shop.walk(client, shop.LEDGER, limit=100)]
        a.exactly(listed, _entry_ids(stand_db, account), ordered=True)


def test_c6_ledger_pages_through_offset_without_gaps_or_repeats(api, stand_db, cleanup, case):
    """R8, P4 (D-0018): limit is respected and offset walks the whole ledger, newest first, each entry once."""
    client, account = _holder(api, stand_db, cleanup, case, "1.00")
    for _ in range(4):
        shop.top_up(stand_db, account, "1.00")

    first = shop.page(client, shop.LEDGER, limit=2, offset=0)
    assert len(first["items"]) == 2
    assert first["total"] == 5

    listed = [item["id"] for item in shop.walk(client, shop.LEDGER, limit=2)]
    assert listed == _entry_ids(stand_db, account)
    assert len(listed) == 5


def test_c7_ledger_default_page_is_20(api, stand_db, cleanup, case):
    """R8, P1: without limit a page holds 20 entries; offset 20 gives the 21st; total 21."""
    client, account = _holder(api, stand_db, cleanup, case, "1.00")
    for _ in range(20):
        shop.top_up(stand_db, account, "1.00")

    body = a.status(client.get(shop.LEDGER), 200)
    assert len(a.is_list(body, "items")) == 20
    assert (a.field(body, "total"), a.field(body, "limit"), a.field(body, "offset")) == (21, 20, 0)
    rest = a.status(client.get(shop.LEDGER, params={"offset": 20}), 200)
    assert len(a.is_list(rest, "items")) == 1
    assert (rest["total"], rest["limit"], rest["offset"]) == (21, 20, 20)


@pytest.mark.parametrize("with_account", [pytest.param(False, id="no_account"), pytest.param(True, id="no_entries")])
def test_c8_nothing_to_show_is_an_empty_list(api, stand_db, cleanup, case, with_account):
    """R8, P5: no account, or an account with no entries — items is an empty list, not null or an error; total 0."""
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)
    if with_account:
        shop.no_account_yet(client)
        shop.own_account(stand_db, cleanup, customer, "0.00")

    body = a.status(client.get(shop.LEDGER), 200)
    assert a.is_list(body, "items") == []
    assert set(body) == shop.PAGE_FIELDS, f"page envelope: {body!r}"
    assert a.field(body, "total") == 0


@pytest.mark.parametrize(
    ("params", "code"),
    [
        pytest.param({"limit": 0}, None, id="limit_0"),
        pytest.param({"limit": 101}, None, id="limit_101"),
        pytest.param({"offset": -1}, None, id="offset_negative"),
        pytest.param({"offset": 2**31}, None, id="offset_past_int32"),
    ],
)
def test_c9_ledger_paging_is_validated(api, params, code):
    """R8, P2: limit is 1..100, offset 0..2147483647 — validation_failed, not a page."""
    body = a.error(shop.as_customer(api, shop.ANNA).get(shop.LEDGER, params=params), "validation", code=code)
    assert "items" not in body

