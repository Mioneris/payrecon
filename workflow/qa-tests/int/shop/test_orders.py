"""Orders of a customer: placing at the catalog price, the owner boundary, auth of the entries (R1-R5, R9, R10).

Rules — scratchpad-customers-catalog-orders.md § Design (S1: written before the code). Orders whose storage diff or
listing must be exact belong to a customer of the test's own (`shop.own_customer`): the seed customers are shared
by every xdist worker. Each such test reads the catalog first, so on a stand without the feature it fails on behaviour.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from qa.kit import assertions as a
from qa.support import shop


def _order_paths(order_id: uuid.UUID) -> list[tuple[str, str, dict]]:
    return [
        ("POST", shop.ORDERS, {"json": {"product_id": str(shop.MUG)}}),
        ("GET", shop.ORDERS, {}),
        ("GET", f"{shop.ORDERS}/{order_id}", {}),
    ]


ENTRIES = [
    pytest.param(0, id="place"),
    pytest.param(1, id="list"),
    pytest.param(2, id="get"),
]


# ---------------------------------------------------------------- R1: the customer entries need a valid token


@pytest.mark.parametrize("entry", ENTRIES)
def test_c1_no_token_is_token_missing(api, entry):
    method, path, kwargs = _order_paths(uuid.uuid4())[entry]
    a.error(api.anonymous().request(method, path, **kwargs), "unauthorized", code="token_missing")


@pytest.mark.parametrize("entry", ENTRIES)
@pytest.mark.parametrize(
    "authorization",
    [
        pytest.param("Bearer qa.garbage.token", id="garbage"),
        pytest.param("Basic cWE6cWE=", id="not_bearer"),
        pytest.param("Bearer", id="empty_bearer"),
    ],
)
def test_c2_unusable_token_is_token_invalid(api, entry, authorization):
    method, path, kwargs = _order_paths(uuid.uuid4())[entry]
    response = api.anonymous().with_headers(Authorization=authorization).request(method, path, **kwargs)
    a.error(response, "unauthorized", code="token_invalid")


def _forged(token: str, *, kid: str | None) -> str:
    """The claims of a genuine token signed by a key the service never had."""
    claims = jwt.decode(token, options={"verify_signature": False})
    header = jwt.get_unverified_header(token)
    return jwt.encode(
        claims, Ed25519PrivateKey.generate(), algorithm="EdDSA", headers={"kid": kid or header["kid"]}
    )


@pytest.mark.parametrize("entry", ENTRIES)
@pytest.mark.parametrize("same_kid", [pytest.param(True, id="same_kid"), pytest.param(False, id="unknown_kid")])
def test_c3_foreign_signature_is_token_invalid(api, stand_db, cleanup, case, entry, same_kid):
    """R1: a token signed by another key is refused even with the kid of the service's own key; nothing is written."""
    shop.catalog_price(api, shop.MUG)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    genuine = a.field(shop.login(api, customer), "access_token")
    forged = _forged(genuine, kid=None if same_kid else uuid.uuid4().hex)

    method, path, kwargs = _order_paths(uuid.uuid4())[entry]
    with a.db_diff(stand_db, shop.ORDERS_OF, (customer,)):
        response = api.anonymous().as_token(forged).request(method, path, **kwargs)
    a.error(response, "unauthorized", code="token_invalid")


# ---------------------------------------------------------------- R3, R4: the order the server writes


@pytest.mark.parametrize("product_id", [shop.HEADPHONES, shop.BACKPACK], ids=["headphones", "backpack"])
def test_c4_place_order_at_catalog_price(api, stand_db, cleanup, case, product_id):
    """R3, R4, R10: one row — the token's customer, the catalog price, unpaid, no paid_at; accounts untouched."""
    price = shop.catalog_price(api, product_id)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)

    with (
        a.db_diff(
            stand_db,
            shop.ORDERS_OF,
            (customer,),
            inserted=[{
                "id": a.ANY,
                "customer_id": customer,
                "product_id": product_id,
                "amount": price,
                "status": "unpaid",
                "paid_at": None,
            }],
        ),
        # The seeded accounts and the customer's own (none): accounts of parallel tests (own_account) come and go.
        a.unchanged(
            stand_db,
            "SELECT id, customer_id, currency, balance FROM shop.accounts WHERE customer_id = ANY(%s) ORDER BY id",
            ([*shop.SEED_CUSTOMERS, customer],),
        ),
    ):
        order = shop.place_order(client, product_id)

    assert set(order) == shop.ORDER_FIELDS, f"OrderOut fields: {order!r}"
    assert order["product_id"] == str(product_id)
    assert order["amount"] == f"{price:.2f}", f"amount must be the two-decimal string of the price: {order!r}"
    assert order["status"] == "unpaid"
    assert order["paid_at"] is None
    created_at = datetime.fromisoformat(order["created_at"])
    assert created_at.tzinfo is not None, f"created_at without a zone: {order['created_at']!r}"
    assert abs(datetime.now(UTC) - created_at) < timedelta(minutes=5)

    stored_at = stand_db.scalar("SELECT created_at FROM shop.orders WHERE id = %s", (uuid.UUID(order["id"]),))
    assert abs(stored_at - created_at) < timedelta(seconds=1), f"created_at {created_at} vs stored {stored_at}"


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param({"amount": "0.01"}, id="amount"),
        pytest.param({"price": "0.01"}, id="price"),
        pytest.param({"customer_id": str(shop.BORIS)}, id="customer_id"),
    ],
)
def test_c5_client_cannot_set_price_or_owner(api, stand_db, cleanup, case, extra):
    """R3: the body is {product_id} only — a price or an owner from the client is refused and nothing is written."""
    shop.catalog_price(api, shop.HEADPHONES)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)

    with a.db_diff(stand_db, shop.ORDERS_OF, (customer,)):
        response = client.post(shop.ORDERS, json={"product_id": str(shop.HEADPHONES), **extra})
    a.error(response, "validation")


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({}, id="missing"),
        pytest.param({"product_id": "not-a-uuid"}, id="not_uuid"),
        pytest.param({"product_id": None}, id="null"),
    ],
)
def test_c6_place_order_body_is_validated(api, stand_db, cleanup, case, payload):
    shop.catalog_price(api, shop.MUG)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)

    with a.db_diff(stand_db, shop.ORDERS_OF, (customer,)):
        response = client.post(shop.ORDERS, json=payload)
    a.error(response, "validation")


def test_c7_unknown_product_is_not_found_and_nothing_written(api, stand_db, cleanup, case):
    """R5: a product absent from the catalog — product_not_found, no order row."""
    unknown = uuid.uuid4()
    catalog = shop.walk(api.anonymous(), shop.PRODUCTS, limit=100)
    assert str(unknown) not in {item["id"] for item in catalog}
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)

    with a.db_diff(stand_db, shop.ORDERS_OF, (customer,)):
        response = client.post(shop.ORDERS, json={"product_id": str(unknown)})
    body = a.error(response, "not_found", code="product_not_found")
    assert a.field(body, "extra.product_id") == str(unknown)


# ---------------------------------------------------------------- R2: the owner boundary


def test_c8_order_of_another_customer_reads_as_absent(api, stand_db, cleanup):
    """R2: a foreign order and a missing one answer the same order_not_found; the owner still reads it."""
    anna = shop.as_customer(api, shop.ANNA)
    boris = shop.as_customer(api, shop.BORIS)
    order = shop.place_order(boris, shop.MUG)
    order_id = uuid.UUID(order["id"])
    cleanup.add(f"order {order_id}", lambda: stand_db.execute("DELETE FROM shop.orders WHERE id = %s", (order_id,)))

    slice_sql = "SELECT id, customer_id, product_id, amount, status, paid_at FROM shop.orders WHERE id = %s"
    with a.db_diff(stand_db, slice_sql, (order_id,)):
        foreign = a.error(anna.get(f"{shop.ORDERS}/{order_id}"), "not_found", code="order_not_found")
    assert a.field(foreign, "extra.order_id") == str(order_id)

    missing_id = uuid.uuid4()
    missing = a.error(anna.get(f"{shop.ORDERS}/{missing_id}"), "not_found", code="order_not_found")
    assert a.field(missing, "extra.order_id") == str(missing_id)
    assert set(foreign) == set(missing)
    assert foreign["message"] == missing["message"]

    assert a.status(boris.get(f"{shop.ORDERS}/{order_id}"), 200) == order


def test_c9_list_shows_only_own_orders(api, stand_db, cleanup):
    """R2: the seed customers' lists never carry each other's orders."""
    anna = shop.as_customer(api, shop.ANNA)
    boris = shop.as_customer(api, shop.BORIS)
    created: list[uuid.UUID] = []
    cleanup.add("orders of c9", lambda: stand_db.execute("DELETE FROM shop.orders WHERE id = ANY(%s)", (created,)))
    anna_order = uuid.UUID(shop.place_order(anna, shop.MUG)["id"])
    created.append(anna_order)
    boris_order = uuid.UUID(shop.place_order(boris, shop.MUG)["id"])
    created.append(boris_order)

    for client, owner, own, foreign in ((anna, shop.ANNA, anna_order, boris_order),
                                       (boris, shop.BORIS, boris_order, anna_order)):
        listed = [uuid.UUID(item["id"]) for item in shop.walk(client, shop.ORDERS, limit=100)]
        assert own in listed
        assert foreign not in listed
        strangers = stand_db.all(
            "SELECT id, customer_id FROM shop.orders WHERE id = ANY(%s) AND customer_id <> %s", (listed, owner)
        )
        assert strangers == [], f"list of {owner} carries orders of others: {strangers!r}"


def test_c10_get_order_has_the_order_shape(api, stand_db, cleanup, case):
    """E6, R10: the owner reads the order as OrderOut, amount as a string."""
    price = shop.catalog_price(api, shop.MUG)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)
    placed = shop.place_order(client, shop.MUG)

    got = a.status(client.get(f"{shop.ORDERS}/{placed['id']}"), 200)
    assert got == placed
    assert got["amount"] == f"{price:.2f}"


def test_c11_get_order_path_must_be_uuid(api):
    anna = shop.as_customer(api, shop.ANNA)
    a.error(anna.get(f"{shop.ORDERS}/not-a-uuid"), "validation")


# ---------------------------------------------------------------- R9: the customer's list


def test_c12_own_orders_newest_first_through_offset(api, stand_db, cleanup, case):
    """R9, P4 (D-0018): id DESC, limit respected, offset gives the next page without gaps or repeats, total 3."""
    shop.catalog_price(api, shop.MUG)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)
    placed = [shop.place_order(client, product) for product in (shop.MUG, shop.HEADPHONES, shop.BACKPACK)]

    first = shop.page(client, shop.ORDERS, limit=2, offset=0)
    second = shop.page(client, shop.ORDERS, limit=2, offset=2)

    newest_first = sorted((o["id"] for o in placed), key=uuid.UUID, reverse=True)
    a.exactly([o["id"] for o in a.is_list(first, "items")], newest_first[:2], ordered=True)
    a.exactly([o["id"] for o in a.is_list(second, "items")], newest_first[2:], ordered=True)
    assert (first["total"], second["total"]) == (3, 3)
    by_id = {o["id"]: o for o in placed}
    for item in [*first["items"], *second["items"]]:
        assert item == by_id[item["id"]], f"listed order differs from the placed one: {item!r}"
    # Placed one after another, the newer order has the greater id: the list is newest first.
    assert [o["id"] for o in reversed(placed)] == newest_first


def test_c13_own_orders_default_page_is_20(api, stand_db, cleanup, case):
    """R9, P1: without limit the page holds 20 items; offset 20 gives the 21st; total 21."""
    shop.catalog_price(api, shop.MUG)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)
    for _ in range(21):
        shop.place_order(client, shop.MUG)

    body = a.status(client.get(shop.ORDERS), 200)
    assert len(a.is_list(body, "items")) == 20
    assert (a.field(body, "total"), a.field(body, "limit"), a.field(body, "offset")) == (21, 20, 0)
    rest = a.status(client.get(shop.ORDERS, params={"offset": 20}), 200)
    assert len(a.is_list(rest, "items")) == 1
    assert (rest["total"], rest["limit"], rest["offset"]) == (21, 20, 20)
    assert {o["id"] for o in body["items"]}.isdisjoint({o["id"] for o in rest["items"]})


def test_c14_new_customer_has_empty_list(api, stand_db, cleanup, case):
    """R9, P5: no orders — items is an empty list, not null, total 0."""
    shop.catalog_price(api, shop.MUG)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    body = a.status(shop.as_customer(api, customer).get(shop.ORDERS), 200)
    assert a.is_list(body, "items") == []
    assert set(body) == shop.PAGE_FIELDS, f"page envelope: {body!r}"
    assert a.field(body, "total") == 0

