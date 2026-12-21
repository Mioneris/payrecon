"""S1 — without a token, 401: the shop's private endpoints and the operator's merchant endpoints refuse anonymous calls.

Every request is otherwise valid: a list's parameters and a body are validated before the token, so an invalid
request would answer 422 and hide the 401.
"""

import uuid
from typing import Any

import httpx
import pytest


def _product_id(shop: httpx.Client) -> str:
    response = shop.get("/v1/products", params={"limit": 1, "offset": 0})
    assert response.status_code == 200, response.text
    return response.json()["items"][0]["id"]


def _private_requests(shop: httpx.Client) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        ("GET", "/v1/orders", {"params": {"limit": 20, "offset": 0}}),
        ("POST", "/v1/orders", {"json": {"product_id": _product_id(shop)}}),
        ("GET", "/v1/account", {}),
    ]


@pytest.mark.parametrize("index", range(3), ids=["list_orders", "place_order", "get_account"])
def test_shop_without_token_is_401_token_missing(shop: httpx.Client, index: int) -> None:
    method, url, kwargs = _private_requests(shop)[index]

    response = shop.request(method, url, **kwargs)

    assert response.status_code == 401, response.text
    assert response.json()["code"] == "token_missing"
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("index", range(3), ids=["list_orders", "place_order", "get_account"])
def test_shop_with_garbage_token_is_401_token_invalid(shop: httpx.Client, index: int) -> None:
    method, url, kwargs = _private_requests(shop)[index]

    response = shop.request(method, url, headers={"Authorization": "Bearer garbage"}, **kwargs)

    assert response.status_code == 401, response.text
    assert response.json()["code"] == "token_invalid"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_paymock_create_payment_without_key_is_401_api_key_missing(paymock: httpx.Client) -> None:
    response = paymock.post(
        "/v1/payments",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"amount": "12.50", "currency": "USD", "merchant_reference": str(uuid.uuid4())},
    )

    assert response.status_code == 401, response.text
    assert response.json()["code"] == "api_key_missing"
    assert response.headers["WWW-Authenticate"] == "Bearer"
