"""Top-ups through the operator: R1 — the buyer pays the operator's payment by card; R2 — the operator's webhook
credits the balance exactly once, a repeated event changes nothing.
"""

import uuid

import flows
import httpx
from conftest import Buyer

CREDIT_WAIT_S = 20


def _credited(shop: httpx.Client, paymock: httpx.Client, buyer: Buyer, amount: str) -> dict:
    """A top-up of ``amount`` paid by the success card and credited."""
    created = flows.top_up(shop, buyer.headers, amount)
    flows.ok(flows.confirm(paymock, created["payment_id"], created["client_secret"]))
    credited = flows.wait_top_up(shop, buyer.headers, created["id"], {"succeeded"}, CREDIT_WAIT_S)
    return {**created, **credited}


def test_top_up_paid_by_card_is_credited_by_the_webhook(
    shop: httpx.Client, paymock: httpx.Client, merchant_headers: dict[str, str], buyer: Buyer
) -> None:
    created = flows.top_up(shop, buyer.headers, "25.50")
    assert created["status"] == "pending", created
    assert created["payment_id"], created
    assert created["client_secret"], created

    confirmed = flows.ok(flows.confirm(paymock, created["payment_id"], created["client_secret"]))
    assert confirmed["status"] == "succeeded", confirmed
    top_up = flows.wait_top_up(shop, buyer.headers, created["id"], {"succeeded"}, CREDIT_WAIT_S)

    assert top_up["credited_via"] == "webhook", top_up
    assert top_up["amount"] == "25.50"
    assert flows.balance(shop, buyer.headers) == "25.50"
    ledger = flows.ledger_all(shop, buyer.headers)
    assert [(e["kind"], e["amount"], e["top_up_id"], e["balance_after"]) for e in ledger] == [
        ("topup_credit", "25.50", created["id"], "25.50")
    ]
    assert created["id"] in {t["id"] for t in flows.top_ups_all(shop, buyer.headers)}
    delivered = flows.wait_until(
        lambda: flows.deliveries(paymock, merchant_headers, created["payment_id"]),
        lambda items: any(d["status"] == "delivered" for d in items),
        CREDIT_WAIT_S,
    )
    assert [(d["trigger"], d["status"], d["response_code"]) for d in delivered] == [("auto", "delivered", 200)]


def test_top_up_with_declined_card_fails_and_credits_nothing(
    shop: httpx.Client, paymock: httpx.Client, buyer: Buyer
) -> None:
    created = flows.top_up(shop, buyer.headers, "10.00")

    confirmed = flows.ok(flows.confirm(paymock, created["payment_id"], created["client_secret"], flows.DECLINE_CARD))
    top_up = flows.wait_top_up(shop, buyer.headers, created["id"], {"failed", "succeeded"}, CREDIT_WAIT_S)

    assert confirmed["status"] == "failed", confirmed
    assert top_up["status"] == "failed", top_up
    assert top_up["credited_via"] is None
    assert flows.balance(shop, buyer.headers) == "0.00"
    assert flows.ledger_all(shop, buyer.headers) == []


def test_top_up_repeated_with_its_key_is_the_same_top_up(shop: httpx.Client, buyer: Buyer) -> None:
    key = str(uuid.uuid4())
    first = flows.create_top_up(shop, buyer.headers, "30.00", key)

    repeat = flows.create_top_up(shop, buyer.headers, "30.00", key)
    other_amount = flows.create_top_up(shop, buyer.headers, "31.00", key)

    assert first.status_code == 201, first.text
    assert "Idempotent-Replayed" not in first.headers
    assert repeat.status_code == 201, repeat.text
    assert repeat.json()["id"] == first.json()["id"]
    assert repeat.headers["Idempotent-Replayed"] == "true"
    assert other_amount.status_code == 409, other_amount.text
    assert other_amount.json()["code"] == "idempotency_key_reused"
    assert len(flows.top_ups_all(shop, buyer.headers)) == 1


def test_repeated_webhook_of_a_credited_top_up_changes_nothing(
    shop: httpx.Client, paymock: httpx.Client, merchant_headers: dict[str, str], webhook_secret: str, buyer: Buyer
) -> None:
    top_up = _credited(shop, paymock, buyer, "15.00")
    (auto,) = flows.deliveries(paymock, merchant_headers, top_up["payment_id"])

    flows.redeliver(paymock, merchant_headers, auto["event_id"])
    manual = flows.wait_until(
        lambda: [
            d for d in flows.deliveries(paymock, merchant_headers, top_up["payment_id"]) if d["trigger"] == "manual"
        ],
        lambda items: bool(items) and items[0]["status"] != "scheduled",
        CREDIT_WAIT_S,
    )
    replayed = flows.signed_replay(shop, webhook_secret, flows.find_event(paymock, merchant_headers, auto["event_id"]))

    assert [(d["status"], d["response_code"]) for d in manual] == [("delivered", 200)]
    assert flows.ok(replayed) == {"outcome": "duplicate"}
    assert flows.balance(shop, buyer.headers) == "15.00"
    assert len(flows.ledger_all(shop, buyer.headers)) == 1
    assert flows.get_top_up(shop, buyer.headers, top_up["id"])["credited_via"] == "webhook"
