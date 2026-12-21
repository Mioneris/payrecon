"""R7 — "one check": a balance of 100.00 and two payments of 80.00 sent at the same moment. Exactly one is paid, the
other is refused with ``insufficient_funds``, the balance is 20.00 and the ledger holds one debit.

What it catches: a check of the balance before the write without a lock on the account lets both payments see 100.00
and both pass — two ``paid`` orders and a balance of -60.00, or a 500 on ``CHECK balance >= 0``. A 503 ``busy`` is a
failure too: with 100.00 on the account the only right refusal is ``insufficient_funds``.

Twenty fresh buyers, one race each: the report has twenty lines, and every line asserts that the two payments
overlapped in time — the race did happen.
"""

import asyncio
import time
from collections.abc import Callable

import flows
import httpx
import pytest
from conftest import TIMEOUT_S, Buyer

RACES = 20
FUNDED = "100.00"
PRODUCT_SKU = "HEADPHONES-80"
FUND_WAIT_S = 30


@pytest.fixture(scope="module")
def funded_buyers(shop: httpx.Client, paymock: httpx.Client, customer_factory: Callable[[], Buyer]) -> list[Buyer]:
    """Twenty buyers with 100.00 each, credited by the webhook: all top-ups are made and paid first, then awaited."""
    buyers = [customer_factory() for _ in range(RACES)]
    top_ups = [flows.top_up(shop, buyer.headers, FUNDED) for buyer in buyers]
    for top_up in top_ups:
        flows.ok(flows.confirm(paymock, top_up["payment_id"], top_up["client_secret"]))
    for buyer, top_up in zip(buyers, top_ups, strict=True):
        flows.wait_top_up(shop, buyer.headers, top_up["id"], {"succeeded"}, FUND_WAIT_S)
    return buyers


@pytest.fixture(scope="module")
def product_id(shop: httpx.Client) -> str:
    products = flows.ok(shop.get("/v1/products", params={"limit": 100, "offset": 0}))["items"]
    (product,) = (p for p in products if p["sku"] == PRODUCT_SKU)
    assert product["price"] == "80.00", product
    return product["id"]


type Timed = tuple[httpx.Response, float, float]


async def _pay_both(base_url: str, headers: dict[str, str], order_ids: tuple[str, str]) -> tuple[Timed, Timed]:
    """Both payments on two warm connections: each request is on the wire before either answer is read."""
    limits = httpx.Limits(max_connections=2, max_keepalive_connections=2)
    async with httpx.AsyncClient(base_url=base_url, timeout=TIMEOUT_S, limits=limits) as client:
        # Two requests at once open both connections, so the payments do not wait on a handshake.
        await asyncio.gather(client.get("/v1/account", headers=headers), client.get("/v1/account", headers=headers))

        async def pay(order_id: str) -> Timed:
            started = time.perf_counter()
            response = await client.post(f"/v1/orders/{order_id}/pay", headers=headers)
            return response, started, time.perf_counter()

        return await asyncio.gather(pay(order_ids[0]), pay(order_ids[1]))


@pytest.mark.parametrize("n", range(RACES))
def test_two_simultaneous_payments_over_the_balance_pay_exactly_one(
    n: int, shop: httpx.Client, funded_buyers: list[Buyer], product_id: str
) -> None:
    buyer = funded_buyers[n]
    orders = tuple(
        flows.ok(shop.post("/v1/orders", headers=buyer.headers, json={"product_id": product_id}), 201)["id"]
        for _ in range(2)
    )
    assert len(orders) == 2

    first, second = asyncio.run(_pay_both(str(shop.base_url), buyer.headers, (orders[0], orders[1])))

    (_, start_a, end_a), (_, start_b, end_b) = first, second
    assert max(start_a, start_b) < min(end_a, end_b), "the two payments did not overlap: no race"
    answers = {response.status_code: response for response, _, _ in (first, second)}
    assert sorted(answers) == [200, 422], [r.text for r, _, _ in (first, second)]
    assert answers[422].json()["code"] == "insufficient_funds", answers[422].text
    paid_id = answers[200].json()["id"]
    statuses = {
        order_id: flows.ok(shop.get(f"/v1/orders/{order_id}", headers=buyer.headers))["status"] for order_id in orders
    }
    assert sorted(statuses.values()) == ["paid", "unpaid"], statuses
    assert statuses[paid_id] == "paid"
    assert flows.balance(shop, buyer.headers) == "20.00"
    ledger = flows.ledger_all(shop, buyer.headers)
    assert [(e["kind"], e["amount"], e["balance_after"], e["order_id"]) for e in ledger] == [
        ("topup_credit", "100.00", "100.00", None),
        ("order_debit", "-80.00", "20.00", paid_id),
    ]
