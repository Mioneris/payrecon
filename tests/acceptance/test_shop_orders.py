"""Orders of the shop: S2 — another customer's order is 404; S3 — the amount comes from the server's catalog;
S4 — paying with a zero balance is refused and writes nothing (I3).
"""

import uuid

import httpx
from conftest import Buyer

HEADPHONES_SKU = "HEADPHONES-80"


def _product(shop: httpx.Client, sku: str) -> dict:
    response = shop.get("/v1/products", params={"limit": 20, "offset": 0})
    assert response.status_code == 200, response.text
    by_sku = {item["sku"]: item for item in response.json()["items"]}
    assert sku in by_sku, sorted(by_sku)
    return by_sku[sku]


def _place_order(shop: httpx.Client, buyer: Buyer, product_id: str) -> dict:
    response = shop.post("/v1/orders", headers=buyer.headers, json={"product_id": product_id})
    assert response.status_code == 201, response.text
    return response.json()


def test_foreign_order_is_404_like_a_missing_one(shop: httpx.Client, customer_factory) -> None:
    owner, stranger = customer_factory(), customer_factory()
    order = _place_order(shop, owner, _product(shop, HEADPHONES_SKU)["id"])

    for order_id in (order["id"], str(uuid.uuid4())):
        got = shop.get(f"/v1/orders/{order_id}", headers=stranger.headers)
        paid = shop.post(f"/v1/orders/{order_id}/pay", headers=stranger.headers)

        assert got.status_code == 404, got.text
        assert got.json()["code"] == "order_not_found"
        assert paid.status_code == 404, paid.text
        assert paid.json()["code"] == "order_not_found"

    own = shop.get(f"/v1/orders/{order['id']}", headers=owner.headers)
    assert own.status_code == 200, own.text
    assert own.json()["status"] == "unpaid"


def test_order_amount_comes_from_the_catalog(shop: httpx.Client, buyer: Buyer) -> None:
    product = _product(shop, HEADPHONES_SKU)

    order = _place_order(shop, buyer, product["id"])
    forged = shop.post("/v1/orders", headers=buyer.headers, json={"product_id": product["id"], "amount": "0.01"})

    assert product["price"] == "80.00"
    assert order["amount"] == product["price"]
    assert order["status"] == "unpaid"
    assert forged.status_code == 422, forged.text
    assert forged.json()["code"] == "validation_failed"


def test_pay_with_zero_balance_is_insufficient_funds_and_writes_nothing(shop: httpx.Client, buyer: Buyer) -> None:
    order = _place_order(shop, buyer, _product(shop, HEADPHONES_SKU)["id"])

    paid = shop.post(f"/v1/orders/{order['id']}/pay", headers=buyer.headers)

    assert paid.status_code == 422, paid.text
    assert paid.json()["code"] == "insufficient_funds"
    after = shop.get(f"/v1/orders/{order['id']}", headers=buyer.headers).json()
    account = shop.get("/v1/account", headers=buyer.headers).json()
    ledger = shop.get("/v1/account/ledger", headers=buyer.headers, params={"limit": 20, "offset": 0}).json()
    assert after["status"] == "unpaid"
    assert after["paid_at"] is None
    assert account == {"currency": "USD", "balance": "0.00"}
    assert ledger["total"] == 0
    assert ledger["items"] == []
