"""R3 — a webhook the operator lost is made up by the reconciliation with the operator's feed; R4 — the lost webhook
arriving late, after the reconciliation, credits nothing twice.

The operator drops the one webhook of the payment by a fault rule. A late event is seen from outside only in the
shop's answer to it (the shop keeps no public journal of webhooks), so the event of the feed is replayed signed as
the operator would; the operator's own manual resend is checked by its effect — the balance and the ledger stay.
"""

from collections.abc import Callable
from dataclasses import dataclass

import flows
import httpx
import pytest
from conftest import Buyer

AMOUNT = "40.00"
WAIT_S = 20
RECONCILE_TIMEOUT_S = 30
RECENT_RUNS = 10


@dataclass(frozen=True, slots=True)
class Recovered:
    buyer: Buyer
    top_up_id: str
    payment_id: str
    event_id: str


@pytest.fixture(scope="module")
def recovered(
    shop: httpx.Client,
    paymock: httpx.Client,
    merchant_headers: dict[str, str],
    panel_headers: dict[str, str],
    customer_factory: Callable[[], Buyer],
) -> Recovered:
    """A top-up paid at the operator whose webhook was dropped, then credited by a reconciliation run."""
    buyer = customer_factory()
    created = flows.top_up(shop, buyer.headers, AMOUNT)
    rule = {"mode": "drop", "payment_id": created["payment_id"], "remaining": 1}
    flows.ok(paymock.post("/v1/fault-rules", headers=merchant_headers, json=rule), 201)
    flows.ok(flows.confirm(paymock, created["payment_id"], created["client_secret"]))

    (dropped,) = flows.wait_until(
        lambda: flows.deliveries(paymock, merchant_headers, created["payment_id"]),
        lambda items: any(d["status"] == "dropped" for d in items),
        WAIT_S,
    )
    # The webhook is lost: the shop knows nothing of the payment yet.
    assert flows.get_top_up(shop, buyer.headers, created["id"])["status"] == "pending"

    flows.reconcile(shop, panel_headers, RECONCILE_TIMEOUT_S)
    flows.wait_top_up(shop, buyer.headers, created["id"], {"succeeded"}, WAIT_S)
    return Recovered(buyer, created["id"], created["payment_id"], dropped["event_id"])


def _recovered_items(shop: httpx.Client, panel_headers: dict[str, str]) -> list[dict]:
    """The ``recovered`` items of the latest runs: a scheduled run may have come before the manual one."""
    runs = flows.ok(shop.get("/v1/reconciliation/runs", headers=panel_headers, params={"limit": RECENT_RUNS}))
    items: list[dict] = []
    for run in runs["items"]:
        page = flows.ok(
            shop.get(
                f"/v1/reconciliation/runs/{run['id']}/items",
                headers=panel_headers,
                params={"action": "recovered", "limit": 100},
            )
        )
        items.extend(page["items"])
    return items


def test_lost_webhook_is_made_up_by_the_reconciliation(
    shop: httpx.Client, panel_headers: dict[str, str], recovered: Recovered
) -> None:
    top_up = flows.get_top_up(shop, recovered.buyer.headers, recovered.top_up_id)

    assert top_up["status"] == "succeeded"
    assert top_up["credited_via"] == "reconciliation", top_up
    assert flows.balance(shop, recovered.buyer.headers) == AMOUNT
    ledger = flows.ledger_all(shop, recovered.buyer.headers)
    assert [(e["kind"], e["amount"], e["top_up_id"]) for e in ledger] == [("topup_credit", AMOUNT, recovered.top_up_id)]
    items = [i for i in _recovered_items(shop, panel_headers) if i["top_up_id"] == recovered.top_up_id]
    assert [(i["event_id"], i["operator_payment_id"], i["amount"]) for i in items] == [
        (recovered.event_id, recovered.payment_id, AMOUNT)
    ]


def test_late_webhook_after_the_reconciliation_credits_nothing_twice(
    shop: httpx.Client,
    paymock: httpx.Client,
    merchant_headers: dict[str, str],
    webhook_secret: str,
    recovered: Recovered,
) -> None:
    event = flows.find_event(paymock, merchant_headers, recovered.event_id)

    replayed = flows.signed_replay(shop, webhook_secret, event)
    flows.redeliver(paymock, merchant_headers, recovered.event_id)
    manual = flows.wait_manual_delivery(paymock, merchant_headers, recovered.payment_id, WAIT_S)

    assert flows.ok(replayed) == {"outcome": "late"}
    assert [(d["status"], d["response_code"]) for d in manual] == [("delivered", 200)]
    assert flows.balance(shop, recovered.buyer.headers) == AMOUNT
    assert len(flows.ledger_all(shop, recovered.buyer.headers)) == 1
    assert flows.get_top_up(shop, recovered.buyer.headers, recovered.top_up_id)["credited_via"] == "reconciliation"
