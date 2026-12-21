"""A top-up end to end on the stand: the shop creates the payment in qa-paymock, the buyer confirms it there (or does
not), paymock's worker delivers the outcome to `qa-webhook-sink`, the sink forwards it to qa-shop, and the top-up
reaches its final status (R19-R21 of scratchpad-top-up-webhook § Design «Правила для S1»; S1: written before the
code).

Nothing here is signed or posted by the test: the signature is paymock's, made with the stand secret both services
share (compose `x-paymock-merchant`, `x-shop-operator`). Timing of the stand: a dispatcher tick of 1 s, pauses
[1, 1, 1, 1] between attempts, a payment TTL of 5 s with the scheduler's poll behind it (test_expiry, 3.2).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB
from qa.kit.http import Api
from qa.support import paymock, shop, webhooks

AMOUNT = "25.50"
# Confirm → event → dispatcher tick → sink → shop: a few seconds (R19 «~10 s»), with room for a loaded machine.
SETTLED_S = 15.0
# The payment's deadline, the scheduler's lateness (test_expiry EXPIRY_LATENESS_S) and then the delivery.
EXPIRY_LATENESS_S = 4.0


def _buyer(api: Api, stand_db: StandDB, cleanup: Any, case: Any) -> tuple[Api, uuid.UUID, dict[str, Any]]:
    """A customer of the test's own with an empty account and a pending top-up of 25.50; (client, account, top-up)."""
    shop.top_ups_served(api)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    account = shop.own_account(stand_db, cleanup, customer, "0.00")
    client = shop.as_customer(api, customer)
    created = a.status(shop.create_top_up(client, AMOUNT, case.unique("idempotency_key")), 201)
    assert created["status"] == "pending", created
    return client, account, created


def _confirm(request: pytest.FixtureRequest, cleanup: Any, created: dict[str, Any], number: str) -> dict[str, Any]:
    """The buyer's step in paymock: the public confirm with the client_secret the shop handed out."""
    payment = {"id": created["payment_id"], "client_secret": created["client_secret"]}
    return paymock.confirm(paymock.client(request, cleanup), payment, number)


def _reaches(client: Api, top_up_id: str, status: str, *, timeout: float) -> dict[str, Any]:
    """The owner's view of the top-up, once it shows `status` (read the way the client polls it)."""

    def check() -> dict[str, Any]:
        body = a.status(client.get(shop.top_up_path(top_up_id)), 200)
        assert body["status"] == status, f"top-up {top_up_id}: {body!r}"
        return body

    return a.eventually(check, timeout=timeout, interval=0.25)


def _delivered_to_the_shop(stand_db: StandDB, payment_id: str, event_type: str) -> uuid.UUID:
    """paymock's one event of the payment reached the shop: the delivery ended `delivered` with the shop's 200 (the sink
    relays the shop's answer), and the shop journaled it `applied`. Returns the event id."""
    event = webhooks.only_event(stand_db, payment_id)
    assert event["type"] == event_type, event
    delivery = webhooks.only_delivery(stand_db, payment_id, "delivered", timeout=SETTLED_S)
    assert delivery["response_code"] == 200, delivery
    journal = stand_db.all(shop.JOURNAL_OF, (event["id"],))
    assert [(row["outcome"], row["signature_ok"], row["type"]) for row in journal] == [("applied", True, event_type)], (
        journal
    )
    return event["id"]


# ---------------------------------------------------------------- R19: paid by card


def test_c1_confirmed_payment_credits_the_balance_through_the_webhook(api, stand_db, cleanup, case, request):
    """R19: confirm with 4242… → within seconds the top-up is `succeeded` via webhook, the balance is +25.50 and the
    ledger holds its one `topup_credit` entry."""
    client, account, created = _buyer(api, stand_db, cleanup, case)

    assert _confirm(request, cleanup, created, paymock.CARD_SUCCESS)["status"] == "succeeded"
    seen = _reaches(client, created["id"], "succeeded", timeout=SETTLED_S)

    assert seen["credited_via"] == "webhook", seen
    assert seen["credited_at"] is not None, seen
    entries = stand_db.all(shop.LEDGER_OF, (account,))
    assert [(e["kind"], e["amount"], e["balance_after"], e["top_up_id"]) for e in entries] == [
        ("topup_credit", Decimal(AMOUNT), Decimal(AMOUNT), uuid.UUID(created["id"]))
    ], entries
    a.money(a.status(client.get(shop.ACCOUNT), 200)["balance"], AMOUNT)
    _delivered_to_the_shop(stand_db, created["payment_id"], "payment.succeeded")


# ---------------------------------------------------------------- R20: declined


def test_c2_declined_card_fails_the_top_up_without_money(api, stand_db, cleanup, case, request):
    """R20: confirm with 4000…0002 → the top-up is `failed`; no entry, the balance stays zero."""
    client, account, created = _buyer(api, stand_db, cleanup, case)

    assert _confirm(request, cleanup, created, paymock.CARD_DECLINED)["status"] == "failed"
    seen = _reaches(client, created["id"], "failed", timeout=SETTLED_S)

    assert (seen["credited_via"], seen["credited_at"]) == (None, None), seen
    assert stand_db.all(shop.LEDGER_OF, (account,)) == []
    a.money(a.status(client.get(shop.ACCOUNT), 200)["balance"], "0.00")
    _delivered_to_the_shop(stand_db, created["payment_id"], "payment.failed")


# ---------------------------------------------------------------- R21: never paid


def test_c3_unconfirmed_payment_expires_the_top_up(api, stand_db, cleanup, case):
    """R21: nobody confirms → after the payment's TTL (5 s on the stand) the top-up is `expired`; no entry."""
    client, account, created = _buyer(api, stand_db, cleanup, case)
    payment = stand_db.one(paymock.PAYMENT_ROW, (uuid.UUID(created["payment_id"]),))
    until_deadline = max((payment["expires_at"] - datetime.now(UTC)).total_seconds(), 0.0)

    seen = _reaches(client, created["id"], "expired", timeout=until_deadline + EXPIRY_LATENESS_S + SETTLED_S)

    assert (seen["credited_via"], seen["credited_at"]) == (None, None), seen
    assert stand_db.all(shop.LEDGER_OF, (account,)) == []
    _delivered_to_the_shop(stand_db, created["payment_id"], "payment.expired")
