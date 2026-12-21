"""Flows of the acceptance scenarios over HTTP: top up, confirm by card, wait, reconcile, replay an operator's event.

Plain sync httpx and assertions, no pytest: the suite and the host-driven restart scenario (``python -m restart``)
use them alike. A failed step raises ``AssertionError`` with what the service answered.
"""

import datetime as dt
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx

SUCCESS_CARD = "4242424242424242"
DECLINE_CARD = "4000000000000002"
PAGE_LIMIT = 100  # the largest page of both APIs (kit.pagination)
SIGNATURE_HEADER = "Paymock-Signature"
RECONCILIATION_IN_PROGRESS = "reconciliation_in_progress"
FEED_PAGES_BACK = 10


def ok(response: httpx.Response, status: int = 200) -> Any:
    """The JSON body of an answer that must have ``status``."""
    assert response.status_code == status, f"{response.request.method} {response.request.url}: {response.text}"
    return response.json()


def wait_until[T](read: Callable[[], T], done: Callable[[T], bool], timeout_s: float, interval_s: float = 0.2) -> T:
    """Reads until ``done`` holds and returns that value; past the timeout fails with the last value seen."""
    deadline = time.monotonic() + timeout_s
    while True:
        value = read()
        if done(value):
            return value
        if time.monotonic() >= deadline:
            message = f"not done within {timeout_s:g} s, last seen: {value!r}"
            raise AssertionError(message)
        time.sleep(interval_s)


def create_top_up(shop: httpx.Client, headers: dict[str, str], amount: str, key: str | None = None) -> httpx.Response:
    return shop.post(
        "/v1/top-ups", headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())}, json={"amount": amount}
    )


def top_up(shop: httpx.Client, headers: dict[str, str], amount: str, key: str | None = None) -> dict:
    """A new top-up of the buyer: the operator's payment and its client secret come with it."""
    return ok(create_top_up(shop, headers, amount, key), 201)


def confirm(paymock: httpx.Client, payment_id: str, client_secret: str, number: str = SUCCESS_CARD) -> httpx.Response:
    """The buyer pays the operator's payment by a test card: the public confirm, no merchant key."""
    card = {"number": number, "exp_month": 12, "exp_year": dt.datetime.now(dt.UTC).year + 1, "cvc": "123"}
    return paymock.post(f"/v1/payments/{payment_id}/confirm", json={"client_secret": client_secret, "card": card})


def get_top_up(shop: httpx.Client, headers: dict[str, str], top_up_id: str) -> dict:
    return ok(shop.get(f"/v1/top-ups/{top_up_id}", headers=headers))


def wait_top_up(
    shop: httpx.Client, headers: dict[str, str], top_up_id: str, statuses: set[str], timeout_s: float
) -> dict:
    """The top-up once its status is one of ``statuses``."""
    return wait_until(lambda: get_top_up(shop, headers, top_up_id), lambda t: t["status"] in statuses, timeout_s)


def balance(shop: httpx.Client, headers: dict[str, str]) -> str:
    return ok(shop.get("/v1/account", headers=headers))["balance"]


def _all_pages(client: httpx.Client, url: str, headers: dict[str, str], **params: Any) -> list[dict]:
    items: list[dict] = []
    while True:
        page = ok(client.get(url, headers=headers, params={**params, "limit": PAGE_LIMIT, "offset": len(items)}))
        items.extend(page["items"])
        if not page["items"] or len(items) >= page["total"]:
            return items


def ledger_all(shop: httpx.Client, headers: dict[str, str]) -> list[dict]:
    """Every ledger entry of the buyer, oldest first: the API pages them newest first by id, and id order is the
    order of ``balance_after`` (ids are taken under the account lock).
    """
    return list(reversed(_all_pages(shop, "/v1/account/ledger", headers)))


def top_ups_all(shop: httpx.Client, headers: dict[str, str]) -> list[dict]:
    return _all_pages(shop, "/v1/top-ups", headers)


def deliveries(paymock: httpx.Client, merchant_headers: dict[str, str], payment_id: str) -> list[dict]:
    """The operator's webhook deliveries of the payment, newest first."""
    return _all_pages(paymock, "/v1/webhook-deliveries", merchant_headers, payment_id=payment_id)


def redeliver(paymock: httpx.Client, merchant_headers: dict[str, str], event_id: str) -> dict:
    """One more delivery of the event, past the fault rules (the operator's manual resend)."""
    return ok(paymock.post(f"/v1/events/{event_id}/redeliver", headers=merchant_headers), 202)


def wait_manual_delivery(
    paymock: httpx.Client, merchant_headers: dict[str, str], payment_id: str, timeout_s: float
) -> list[dict]:
    """The manual deliveries of the payment once the newest of them is no longer ``scheduled``."""
    return wait_until(
        lambda: [d for d in deliveries(paymock, merchant_headers, payment_id) if d["trigger"] == "manual"],
        lambda items: bool(items) and items[0]["status"] != "scheduled",
        timeout_s,
    )


def find_event(paymock: httpx.Client, merchant_headers: dict[str, str], event_id: str) -> dict:
    """The event as the operator's feed has it, searched from the end: a run's events are among the newest."""
    total = ok(paymock.get("/v1/events", headers=merchant_headers, params={"limit": 1, "offset": 0}))["total"]
    offset = max(0, total - PAGE_LIMIT)
    for _ in range(FEED_PAGES_BACK):
        page = ok(paymock.get("/v1/events", headers=merchant_headers, params={"limit": PAGE_LIMIT, "offset": offset}))
        for event in page["items"]:
            if event["id"] == event_id:
                return event
        if offset == 0:
            break
        offset = max(0, offset - PAGE_LIMIT)
    message = f"event {event_id} is not among the last {FEED_PAGES_BACK} pages of the feed"
    raise AssertionError(message)


def signed_replay(shop: httpx.Client, secret: str, event: dict) -> httpx.Response:
    """Sends the event to the shop's webhook as the operator would: the body signed with the merchant's secret."""
    body = json.dumps(event).encode()
    timestamp = int(time.time())
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json", SIGNATURE_HEADER: f"t={timestamp},v1={digest}"}
    return shop.post("/v1/webhooks/operator", content=body, headers=headers)


def reconcile(shop: httpx.Client, panel_headers: dict[str, str], timeout_s: float) -> dict:
    """A manual reconciliation run to its end; while a scheduled one holds the lock, asks again each second."""
    deadline = time.monotonic() + timeout_s
    while True:
        response = shop.post("/v1/reconciliation/runs", headers=panel_headers)
        if response.status_code == httpx.codes.CONFLICT and response.json().get("code") == RECONCILIATION_IN_PROGRESS:
            assert time.monotonic() < deadline, f"reconciliation still in progress after {timeout_s:g} s"
            time.sleep(1)
            continue
        return ok(response, 201)
