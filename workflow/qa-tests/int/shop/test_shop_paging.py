"""limit/offset paging of the four shop lists (P1-P6 of scratchpad-paymock-payments § Design, D-0018, rule
.claude/rules/pagination.md; S1: written before the code).

Replaces the cursor rules of 2.1/2.2 (D-0014 «empty cursor is the first page» went with the cursor). Exact totals
and walks are checked where the rows belong to the test alone or never change: the catalog (seed), the test's own
customer's orders and ledger. Demo customers is shared with every test that seeds a customer of its own, so its
window is checked for shape and bounds only.
"""

from __future__ import annotations

from typing import Any

import pytest

from qa.kit import assertions as a
from qa.kit.db import StandDB
from qa.kit.http import Api
from qa.support import shop

LISTS = [
    pytest.param(shop.DEMO_CUSTOMERS, id="demo_customers"),
    pytest.param(shop.PRODUCTS, id="products"),
    pytest.param(shop.ORDERS, id="orders"),
    pytest.param(shop.LEDGER, id="ledger"),
]
EXACT_LISTS = [
    pytest.param(shop.PRODUCTS, id="products"),
    pytest.param(shop.ORDERS, id="orders"),
    pytest.param(shop.LEDGER, id="ledger"),
]


def _reader(api: Api, stand_db: StandDB, cleanup: Any, case: Any, path: str) -> tuple[Api, list[str]]:
    """A client of the list and, for an exact list, its rows in the list's order as the store holds them.

    Orders and ledger belong to a customer of the test's own with five rows each (orders id DESC, ledger id DESC);
    the catalog is the seed (id ASC). Demo customers gets no expected rows (shared, see the module doc)."""
    if path in {shop.DEMO_CUSTOMERS, shop.PRODUCTS}:
        expected = [] if path == shop.DEMO_CUSTOMERS else [
            str(row["id"]) for row in stand_db.all("SELECT id FROM shop.products ORDER BY id")
        ]
        return api.anonymous(), expected
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)
    if path == shop.ORDERS:
        for _ in range(5):
            shop.place_order(client, shop.MUG)
        rows = stand_db.all("SELECT id FROM shop.orders WHERE customer_id = %s ORDER BY id DESC", (customer,))
    else:
        shop.no_account_yet(client)
        account = shop.own_account(stand_db, cleanup, customer, "1.00")
        for _ in range(4):
            shop.top_up(stand_db, account, "1.00")
        rows = stand_db.all("SELECT id FROM shop.ledger_entries WHERE account_id = %s ORDER BY id DESC", (account,))
    return client, [str(row["id"]) for row in rows]


def _client(api: Api, path: str) -> Api:
    return shop.as_customer(api, shop.ANNA) if path in {shop.ORDERS, shop.LEDGER} else api.anonymous()


# ---------------------------------------------------------------- P1: the envelope


@pytest.mark.parametrize("path", LISTS)
def test_c1_list_without_parameters_is_the_first_page_of_twenty(api, path):
    """P1: exactly {items, total, limit: 20, offset: 0}; the page is the first min(20, total) rows."""
    body = a.status(_client(api, path).get(path), 200)

    assert set(body) == shop.PAGE_FIELDS, f"page envelope: {body!r}"
    assert (body["limit"], body["offset"]) == (20, 0)
    assert isinstance(body["total"], int)
    assert len(a.is_list(body, "items")) <= 20


# ---------------------------------------------------------------- P2: the bounds


@pytest.mark.parametrize("path", LISTS)
@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"offset": -1}, id="offset_negative"),
        pytest.param({"offset": "abc"}, id="offset_not_int"),
        pytest.param({"offset": "1.5"}, id="offset_fraction"),
        pytest.param({"offset": shop.MAX_OFFSET + 1}, id="offset_past_int32"),
    ],
)
def test_c2_out_of_range_offset_is_validation_failed(api, path, params):
    """P2: offset outside 0..2147483647 or not an integer — validation_failed, no page. The limit bounds did not
    change with D-0018: test_catalog c3, test_account_stand c9."""
    body = a.error(_client(api, path).get(path, params=params), "validation")
    assert "items" not in body


@pytest.mark.parametrize("path", LISTS)
@pytest.mark.parametrize(("limit", "offset"), [(1, 0), (100, 0), (1, shop.MAX_OFFSET), (100, shop.MAX_OFFSET)])
def test_c3_bounds_are_accepted(api, path, limit, offset):
    """P2, P5: the ends of both ranges are pages; past the end the page is empty, total still the list's size."""
    body = shop.page(_client(api, path), path, limit=limit, offset=offset)
    if offset == shop.MAX_OFFSET:
        assert body["items"] == []


@pytest.mark.parametrize("path", LISTS)
def test_c4_cursor_is_gone(api, path):
    """P2 (removal of the cursor, D-0018): `cursor` is no parameter any more — an unusable value is ignored like any
    unknown parameter, never `invalid_cursor`."""
    response = _client(api, path).get(path, params={"limit": 2, "cursor": "!!not-a-cursor!!"})
    body = a.status(response, 200)
    assert set(body) == shop.PAGE_FIELDS, f"page envelope: {body!r}"
    assert (body["limit"], body["offset"]) == (2, 0)


# ---------------------------------------------------------------- P3, P4, P5: total, the walk, past the end


@pytest.mark.parametrize("path", EXACT_LISTS)
def test_c5_offset_walk_gives_every_row_once_in_order(api, stand_db, cleanup, case, path):
    """P3, P4: walking offset 0, 2, 4… gives each row of the reader's scope exactly once, in the list's order;
    total is that scope's size on every page."""
    client, expected = _reader(api, stand_db, cleanup, case, path)

    pages = [shop.page(client, path, limit=2, offset=offset) for offset in range(0, len(expected) + 2, 2)]

    assert [p["total"] for p in pages] == [len(expected)] * len(pages)
    listed = [item["id"] for p in pages for item in p["items"]]
    assert listed == expected
    assert pages[-1]["items"] == [], "the walk ends with an empty page past the end"


@pytest.mark.parametrize("path", EXACT_LISTS)
def test_c6_total_does_not_depend_on_the_window(api, stand_db, cleanup, case, path):
    """P3: the same total for any limit/offset, the window itself being the rows at those positions."""
    client, expected = _reader(api, stand_db, cleanup, case, path)

    for limit, offset in ((1, 0), (100, 0), (2, 1), (3, len(expected) - 1)):
        body = shop.page(client, path, limit=limit, offset=offset)
        assert body["total"] == len(expected), f"limit={limit} offset={offset}: {body!r}"
        assert [item["id"] for item in body["items"]] == expected[offset:offset + limit]


@pytest.mark.parametrize("path", EXACT_LISTS)
@pytest.mark.parametrize("past", [pytest.param(0, id="offset_eq_total"), pytest.param(7, id="offset_gt_total")])
def test_c7_offset_past_the_end_is_an_empty_page_with_the_total(api, stand_db, cleanup, case, path, past):
    """P5: offset >= total — 200, items [], total still the scope's size."""
    client, expected = _reader(api, stand_db, cleanup, case, path)

    body = shop.page(client, path, limit=20, offset=len(expected) + past)

    assert body["items"] == []
    assert body["total"] == len(expected)


@pytest.mark.parametrize("path", [pytest.param(shop.ORDERS, id="orders"), pytest.param(shop.LEDGER, id="ledger")])
def test_c8_empty_scope_is_an_empty_page_with_zero_total(api, stand_db, cleanup, case, path):
    """P3, P5: a customer with nothing in the list — items [], total 0."""
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))

    body = shop.page(shop.as_customer(api, customer), path, limit=20, offset=0)

    assert (body["items"], body["total"]) == ([], 0)


def test_c9_total_of_the_customers_orders_ignores_other_customers(api, stand_db, cleanup, case):
    """P3: total is the actor's orders only, while another customer's orders sit in the same table."""
    first = shop.own_customer(stand_db, cleanup, case.unique("customer_name", "a"))
    second = shop.own_customer(stand_db, cleanup, case.unique("customer_name", "b"))
    first_client, second_client = shop.as_customer(api, first), shop.as_customer(api, second)
    shop.place_order(first_client, shop.MUG)
    for _ in range(3):
        shop.place_order(second_client, shop.MUG)

    assert shop.page(first_client, shop.ORDERS, limit=20, offset=0)["total"] == 1
    assert shop.page(second_client, shop.ORDERS, limit=20, offset=0)["total"] == 3
    assert stand_db.scalar(
        "SELECT count(*) AS n FROM shop.orders WHERE customer_id = ANY(%s)", ([first, second],)
    ) == 4
