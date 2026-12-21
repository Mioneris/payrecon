"""Demo login and the list of demo customers (R6, R9, R1 for the public entries).

Rules — scratchpad-customers-catalog-orders.md § Design (S1: written before the code).
"""

from __future__ import annotations

import uuid

import jwt
import pytest

from qa.kit import assertions as a
from qa.support import shop

SEED_SLICE = "SELECT id, name FROM shop.customers WHERE id = ANY(%s)"
SEED_ORDERS = "SELECT id, customer_id, product_id, amount, status, paid_at FROM shop.orders WHERE customer_id = ANY(%s)"


def test_c1_login_issues_bearer_token_for_seed_customer(api, stand_db):
    """R6: any seeded customer gets a token naming them; the login writes nothing."""
    body = shop.login(api, shop.ANNA)

    assert a.field(body, "token_type") == "bearer"
    expires_in = a.field(body, "expires_in")
    assert type(expires_in) is int, f"expires_in must be an integer, got {expires_in!r}"
    assert expires_in == shop.DEFAULT_TOKEN_TTL_S
    assert a.field(body, "customer") == {"id": str(shop.ANNA), "name": "Анна"}

    token = a.field(body, "access_token")
    header = jwt.get_unverified_header(token)
    assert header.get("alg") == "EdDSA"
    assert isinstance(header.get("kid"), str)
    assert header["kid"]
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["sub"] == str(shop.ANNA)
    assert claims["aud"] == shop.AUDIENCE
    assert claims["exp"] - claims["iat"] == expires_in

    seed = [shop.ANNA, shop.BORIS]
    with a.unchanged(stand_db, SEED_SLICE, (seed,)), a.unchanged(stand_db, SEED_ORDERS, (seed,)):
        shop.login(api, shop.BORIS)


def test_c2_login_token_acts_as_that_customer(api, stand_db, cleanup):
    """R6: the token from the login of X places and reads the orders of X."""
    anna = shop.as_customer(api, shop.ANNA)

    order = shop.place_order(anna, shop.MUG)
    order_id = uuid.UUID(order["id"])
    cleanup.add(f"order {order_id}", lambda: stand_db.execute("DELETE FROM shop.orders WHERE id = %s", (order_id,)))

    assert stand_db.scalar("SELECT customer_id FROM shop.orders WHERE id = %s", (order_id,)) == shop.ANNA
    assert a.status(anna.get(f"{shop.ORDERS}/{order_id}"), 200)["id"] == str(order_id)


def test_c3_login_of_unknown_customer_is_refused_without_token(api, stand_db):
    """R6: an unknown customer_id gets no token, and nothing is written."""
    unknown = uuid.uuid4()

    response = api.post(shop.DEMO_LOGIN, json={"customer_id": str(unknown)})
    body = a.error(response, "not_found", code="customer_not_found")
    assert a.field(body, "extra.customer_id") == str(unknown)
    assert "access_token" not in body

    assert stand_db.scalar("SELECT count(*) FROM shop.customers WHERE id = %s", (unknown,)) == 0


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({}, id="missing"),
        pytest.param({"customer_id": "not-a-uuid"}, id="not_uuid"),
        pytest.param({"customer_id": str(shop.ANNA), "name": "Анна"}, id="extra_field"),
    ],
)
def test_c4_login_body_is_validated(api, payload):
    """E2: the body is `{customer_id: uuid}` and nothing else (extra=forbid)."""
    body = a.error(api.post(shop.DEMO_LOGIN, json=payload), "validation")
    assert "access_token" not in body


def test_c5_demo_customers_list_every_seed_customer_by_id_asc(api):
    """E1, R9: public list of {id, name}, ascending by id, without repeats.

    One page of 100 (D-0018): parallel tests seed customers of their own, and an offset walk over a list others
    insert into is allowed to shift — exact walks live in test_shop_paging.py, on lists a test owns."""
    items = shop.walk(api.anonymous(), shop.DEMO_CUSTOMERS, limit=100)

    for item in items:
        assert set(item) == {"id", "name"}, f"customer item fields: {item!r}"
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids)), f"repeated customers across pages: {ids!r}"
    assert ids == sorted(ids, key=uuid.UUID), f"not ascending by id: {ids!r}"
    by_id = {uuid.UUID(item["id"]): item["name"] for item in items}
    for customer_id, name in shop.SEED_CUSTOMERS.items():
        assert by_id.get(customer_id) == name, f"seed customer {customer_id} ({name}) missing or renamed: {by_id!r}"

