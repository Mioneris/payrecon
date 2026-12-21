"""Catalog of products and the paging rules shared by every list (R9, R10, R1 for public entries).

Rules — scratchpad-customers-catalog-orders.md § Design (S1: written before the code); paging moved from the cursor to
limit/offset in scratchpad-paymock-payments (D-0018, P1-P6), the rest of paging lives in test_shop_paging.py.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal

import pytest

from qa.kit import assertions as a
from qa.support import shop

MONEY_FORMAT = r"\d+\.\d{2}"


def test_c1_catalog_lists_seed_products_by_id_asc(api, stand_db):
    """E3, R9, R10: public list of {id, sku, title, price}, ascending, price as a two-decimal string."""
    items = shop.walk(api.anonymous(), shop.PRODUCTS, limit=2)

    for item in items:
        assert set(item) == {"id", "sku", "title", "price"}, f"product item fields: {item!r}"
        assert isinstance(item["price"], str), f"price must be a string, got {item['price']!r}"
        assert re.fullmatch(MONEY_FORMAT, item["price"]), f"price is not a two-decimal string: {item['price']!r}"
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids)), f"repeated products across pages: {ids!r}"
    assert ids == sorted(ids, key=uuid.UUID), f"not ascending by id: {ids!r}"

    by_id = {uuid.UUID(item["id"]): item for item in items}
    for product_id, expected in shop.SEED_PRODUCTS.items():
        assert product_id in by_id, f"seed product {product_id} is not in the catalog: {ids!r}"
        assert {k: by_id[product_id][k] for k in ("sku", "title", "price")} == expected

    # The catalog is what the storage holds, not a copy kept elsewhere.
    stored = stand_db.all("SELECT id, price FROM shop.products ORDER BY id")
    assert [str(row["id"]) for row in stored] == ids
    for row in stored:
        assert Decimal(by_id[row["id"]]["price"]) == row["price"]


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(shop.DEMO_CUSTOMERS, id="demo_customers"),
        pytest.param(shop.PRODUCTS, id="products"),
    ],
)
def test_c2_public_lists_need_no_token(api, path):
    """R1: E1 and E3 are public — the anonymous client gets the page envelope (P1)."""
    body = a.status(api.anonymous().get(path), 200)
    assert a.is_list(body, "items")
    assert set(body) == shop.PAGE_FIELDS, f"page envelope: {body!r}"


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(shop.DEMO_CUSTOMERS, id="demo_customers"),
        pytest.param(shop.PRODUCTS, id="products"),
        pytest.param(shop.ORDERS, id="orders"),
    ],
)
@pytest.mark.parametrize(
    ("params", "kind", "code"),
    [
        pytest.param({"limit": 0}, "validation", None, id="limit_0"),
        pytest.param({"limit": 101}, "validation", None, id="limit_101"),
        pytest.param({"limit": "x"}, "validation", None, id="limit_not_int"),
        pytest.param({"offset": -1}, "validation", None, id="offset_negative"),
        pytest.param({"offset": "x"}, "validation", None, id="offset_not_int"),
    ],
)
def test_c3_list_paging_is_validated(api, path, params, kind, code):
    """R9, P2: limit is 1..100, offset is not negative — validation_failed, not a page."""
    client = shop.as_customer(api, shop.ANNA) if path == shop.ORDERS else api.anonymous()
    body = a.error(client.get(path, params=params), kind, code=code)
    assert "items" not in body


def test_c4_limit_bounds_are_accepted(api, stand_db):
    """R9, P2, P3: 1 and 100 are inside the range; three seed products, limit=1 — one item, total 3."""
    for limit in (1, 100):
        body = shop.page(api.anonymous(), shop.PRODUCTS, limit=limit, offset=0)
        assert len(body["items"]) <= limit
    one = shop.page(api.anonymous(), shop.PRODUCTS, limit=1, offset=0)
    assert len(one["items"]) == 1
    assert one["total"] == stand_db.scalar("SELECT count(*) AS n FROM shop.products") == 3
