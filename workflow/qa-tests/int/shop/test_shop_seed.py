"""The demo seed's accounts (revision `917e2ccb5284`): one USD account at zero for every seeded customer.

S3 (pass over the code): customers and products of the seed are read by the API tests (test_demo_login c5,
test_catalog c1); accounts have no entry until 2.2, so their seed is read straight from the stand database.

4.1 (R23 of scratchpad-top-up-webhook § Design «Данные», data revision `20261221_demo_seed_more_customers`; S1:
written before the code): four more demo customers — Вера, Глеб, Дина, Егор (`…0004`-`…0007`) with USD accounts at
zero (`…0104`-`…0107`); `shop.SEED_CUSTOMERS` holds them, so c1 covers their accounts.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from qa.kit import assertions as a
from qa.support import shop

SEED_ACCOUNTS = """
    SELECT id, customer_id, currency, balance FROM shop.accounts WHERE customer_id = ANY(%s) ORDER BY customer_id
"""


def test_c1_every_seed_customer_has_one_usd_account_at_zero(stand_db):
    customers = sorted(shop.SEED_CUSTOMERS)
    rows = stand_db.all(SEED_ACCOUNTS, (customers,))

    expected = [
        {
            "id": uuid.UUID(f"0193f000-0000-7000-8000-0000000001{n:02}"),
            "customer_id": customer,
            "currency": "USD",
            "balance": Decimal("0.00"),
        }
        for n, customer in enumerate(customers, start=1)
    ]
    assert rows == expected


def test_c2_demo_customers_of_4_1_are_listed_with_empty_accounts(api, stand_db):
    """R23: Вера, Глеб, Дина, Егор are on `/demo/customers` under their names, each can sign in and reads a USD
    account at zero; their accounts are `…0104`-`…0107`."""
    listed = {
        uuid.UUID(item["id"]): item["name"] for item in shop.walk(api.anonymous(), shop.DEMO_CUSTOMERS, limit=100)
    }

    for customer_id, name in shop.SEED_CUSTOMERS_4_1.items():
        assert listed.get(customer_id) == name, f"demo customer {customer_id} ({name}) missing or renamed"
        account = a.status(shop.as_customer(api, customer_id).get(shop.ACCOUNT), 200)
        assert account == {"currency": "USD", "balance": "0.00"}, f"{name}: {account!r}"
    rows = stand_db.all(SEED_ACCOUNTS, (sorted(shop.SEED_CUSTOMERS_4_1),))
    assert [(row["id"], row["balance"]) for row in rows] == [
        (uuid.UUID(f"0193f000-0000-7000-8000-00000000010{n}"), Decimal("0.00")) for n in (4, 5, 6, 7)
    ], rows
