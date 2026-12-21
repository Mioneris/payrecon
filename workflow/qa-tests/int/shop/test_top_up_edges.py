"""Edges of top-ups the S3 pass over the code found beyond R1-R23 (scratchpad-top-up-webhook § «Результат /test»):
an event about another payment of the top-up (N1), a repeat of the create of a finished top-up and of a top-up the
operator never got a payment for.

Written after the code (S3): not in the red record; each test is bound to its rule by a NOP at its `Enforced at`.
The red-set files are pinned by sha256 in `qa/.state/red.json`, so these cases live in a file of their own.

Top-ups are seeded in the store (`shop.seed_top_up`, key `seed-<id>`): a top-up made through the API has a real payment
in qa-paymock whose own expiry (TTL 5 s) would race the test. A repeat of the create sends that seeded key.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB
from qa.kit.http import Api
from qa.support import paymock, shop, webhooks

AMOUNT = "25.50"
REPLAYED = "Idempotent-Replayed"


def _customer(api: Api, stand_db: StandDB, cleanup: Any, case: Any) -> tuple[uuid.UUID, uuid.UUID]:
    """A customer of the test's own with an empty account; (customer, account)."""
    shop.top_ups_served(api)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    return customer, shop.own_account(stand_db, cleanup, customer, "0.00")


def _seeded_key(top_up_id: uuid.UUID) -> str:
    """The idempotency key `shop.seed_top_up` gives the row."""
    return f"seed-{top_up_id}"


# ---------------------------------------------------------------- N1: an event about another payment


@pytest.mark.parametrize("event_type", ["payment.succeeded", "payment.failed", "payment.expired"])
def test_c1_event_about_another_payment_of_the_top_up_is_rejected_without_effect(
    api, stand_db, cleanup, case, event_type
):
    """N1 (`commands.py:300`): a signed event naming the top-up but a payment other than the one it holds — 200
    `rejected`; the top-up, the balance and the ledger as they were; the journal keeps the event as rejected. One
    top-up has one payment (reference and key are its id): another payment's fact is not the top-up's."""
    customer, account = _customer(api, stand_db, cleanup, case)
    held = uuid.uuid4()
    top_up_id = shop.seed_top_up(stand_db, customer, AMOUNT, status="pending", payment_id=held)
    other = uuid.uuid4()
    event_id, raw = webhooks.event(event_type, reference=str(top_up_id), payment_id=other)

    with (
        a.db_diff(stand_db, shop.TOP_UP_ROW, (top_up_id,)),
        a.db_diff(stand_db, shop.ACCOUNT_ROW, (account,)),
        a.db_diff(stand_db, shop.LEDGER_OF, (account,)),
        a.db_diff(
            stand_db,
            shop.JOURNAL_OF,
            (event_id,),
            inserted=[
                {
                    "id": a.ANY,
                    "event_id": event_id,
                    "payment_id": other,
                    "type": event_type,
                    "signature_ok": True,
                    "outcome": "rejected",
                }
            ],
        ),
    ):
        response = webhooks.post_to_shop(api, raw, webhooks.sign(raw))

    assert a.status(response, 200) == {"outcome": "rejected"}


# ---------------------------------------------------------------- the repeat of a create, by the top-up's state


@pytest.mark.parametrize("final", ["succeeded", "failed", "expired"])
def test_c2_repeat_of_a_finished_top_up_answers_it_without_a_secret_or_a_call(api, stand_db, cleanup, case, final):
    """`commands.py:181-187`: the repeat of the create of a finished top-up — 201 replayed with the top-up as it is,
    its payment id and no `client_secret` (nothing is left to confirm); the operator is not asked (no payment of the
    reference in qa-paymock: the held id is unknown there, a `get_payment` would fail the request); no row changes."""
    customer, _ = _customer(api, stand_db, cleanup, case)
    held = uuid.uuid4()
    top_up_id = shop.seed_top_up(stand_db, customer, AMOUNT, status=final, payment_id=held)
    client = shop.as_customer(api, customer)

    with a.db_diff(stand_db, shop.TOP_UPS_OF, (customer,)):
        response = shop.create_top_up(client, AMOUNT, _seeded_key(top_up_id))

    body = a.status(response, 201)
    assert response.headers.get(REPLAYED) == "true", dict(response.headers)
    assert set(body) == shop.TOP_UP_CREATED_FIELDS, body
    assert (body["id"], body["status"], body["amount"]) == (str(top_up_id), final, AMOUNT), body
    assert body["payment_id"] == str(held), body
    assert body["client_secret"] is None, f"a finished top-up has nothing to confirm: {body!r}"
    assert stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (str(top_up_id),)) == [], "the operator was asked"


def test_c3_repeat_of_a_top_up_left_created_makes_its_payment(api, stand_db, cleanup, case):
    """`commands.py:181-182` (D-0031; `operator_unavailable` is safe to repeat): a top-up left `created` (the operator
    did not answer the first time) is replayed by the same key and sum into a payment — 201 replayed, `pending`, one
    payment of qa-paymock for the reference with the top-up's sum and key, its `client_secret`; the row holds it."""
    customer, _ = _customer(api, stand_db, cleanup, case)
    top_up_id = shop.seed_top_up(stand_db, customer, AMOUNT, status="created", payment_id=None)
    client = shop.as_customer(api, customer)

    with a.db_diff(
        stand_db,
        shop.TOP_UPS_OF,
        (customer,),
        changed={top_up_id: {"status": "pending", "operator_payment_id": a.ANY}},
    ):
        response = shop.create_top_up(client, AMOUNT, _seeded_key(top_up_id))

    body = a.status(response, 201)
    assert response.headers.get(REPLAYED) == "true", dict(response.headers)
    assert (body["id"], body["status"]) == (str(top_up_id), "pending"), body
    (payment,) = stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (str(top_up_id),))
    assert (payment["idempotency_key"], payment["currency"]) == (str(top_up_id), "USD"), payment
    a.money(payment["amount"], AMOUNT)
    assert body["payment_id"] == str(payment["id"]), (body, payment)
    row = stand_db.one(shop.TOP_UP_ROW, (top_up_id,))
    assert row["operator_payment_id"] == payment["id"], (row, payment)
    full = stand_db.one(paymock.PAYMENT_ROW, (payment["id"],))
    assert body["client_secret"] == full["client_secret"], "client_secret is not the payment's"
