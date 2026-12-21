"""Payments the shop creates by its key (M1-M4 of scratchpad-paymock-payments § Design; S1: written before the code).

Each test reaches the API first and asserts on it, so on a stand without the feature it fails on behaviour (404 of a
route that is not there), not on a missing table. Storage is read from `paymock.payments` / `paymock.events`.
"""

from __future__ import annotations

import threading
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from qa.kit import assertions as a
from qa.kit.http import Api
from qa.support import paymock

PAYMENTS_BY_KEY = (
    "SELECT id, merchant_reference, idempotency_key, amount, currency, status FROM paymock.payments"
    " WHERE idempotency_key = %s"
)


# ---------------------------------------------------------------- M1: creation


def test_c1_created_payment_awaits_payment_with_a_secret_and_a_deadline(request, cleanup, case, stand_db):
    """M1: 201, requires_payment, a client_secret, expires_at = created_at + TTL; one row, no event."""
    api = paymock.merchant(request, cleanup)
    reference, key = paymock.unique(case, "merchant_reference"), paymock.unique(case, "idempotency_key")

    response = api.post(
        paymock.PAYMENTS, json=paymock.payment_body(reference, "12.50"), headers={"Idempotency-Key": key}
    )
    body = a.status(response, 201)

    assert set(body) == paymock.PAYMENT_FIELDS, f"PaymentOut fields: {sorted(body)!r}"
    assert response.headers.get("Idempotent-Replayed") != "true", "a first creation is not a replay"
    assert body["status"] == "requires_payment"
    assert body["amount"] == "12.50"
    assert body["currency"] == "USD"
    assert body["merchant_reference"] == reference
    assert isinstance(body["client_secret"], str), f"client_secret: {body!r}"
    assert body["client_secret"], "client_secret is empty"
    assert body["card_last4"] is None
    assert body["failure_code"] is None
    created = paymock.at(body["created_at"])
    assert paymock.at(body["expires_at"]) - created == timedelta(seconds=paymock.ttl_s())

    row = stand_db.one(paymock.PAYMENT_ROW, (uuid.UUID(body["id"]),))
    assert row is not None, f"no payments row for {body['id']}"
    assert row["merchant_id"] is not None
    assert (row["merchant_reference"], row["idempotency_key"], row["client_secret"]) == (
        reference, key, body["client_secret"],
    )
    assert (row["amount"], row["currency"], row["status"]) == (Decimal("12.50"), "USD", "requires_payment")
    assert (row["card_last4"], row["failure_code"]) == (None, None)
    assert row["expires_at"] == paymock.at(body["expires_at"])
    assert stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (reference,)) == [
        {"id": row["id"], "idempotency_key": key, "amount": Decimal("12.50"), "currency": "USD",
         "status": "requires_payment"},
    ]
    assert stand_db.all(paymock.EVENTS_OF, (row["id"],)) == [], "creation writes no event"


def test_c2_merchant_reads_the_payment_it_created(request, cleanup, case):
    """M1, visibility: GET /payments/{id} gives what creation answered."""
    api = paymock.merchant(request, cleanup)
    created = paymock.new_payment(api, case)

    assert a.status(api.get(paymock.payment_path(created["id"])), 200) == created


def test_c3_unknown_payment_is_payment_not_found(request, cleanup):
    api = paymock.merchant(request, cleanup)
    missing = uuid.uuid4()

    body = a.error(api.get(paymock.payment_path(missing)), "not_found", code="payment_not_found")
    assert a.field(body, "extra.payment_id") == str(missing)


def test_c4_payment_path_must_be_uuid(request, cleanup):
    a.error(paymock.merchant(request, cleanup).get(paymock.payment_path("not-a-uuid")), "validation")


@pytest.mark.parametrize("amount", [pytest.param("0", id="zero"), pytest.param("0.00", id="zero_cents")])
def test_c5_zero_amount_is_amount_invalid_and_nothing_written(request, cleanup, case, stand_db, amount):
    """M1 + Money (> 0): the pattern admits zero, the domain refuses it as amount_invalid naming the amount."""
    api = paymock.merchant(request, cleanup)
    reference, key = paymock.unique(case, "merchant_reference"), paymock.unique(case, "idempotency_key")

    response = api.post(
        paymock.PAYMENTS, json=paymock.payment_body(reference, amount), headers={"Idempotency-Key": key}
    )
    body = a.error(response, "validation", code="amount_invalid")
    assert a.field(body, "extra.amount") == amount
    assert stand_db.all(PAYMENTS_BY_KEY, (key,)) == []


@pytest.mark.parametrize(
    ("change", "headers"),
    [
        pytest.param({}, {}, id="no_idempotency_key"),
        pytest.param({}, {"Idempotency-Key": ""}, id="empty_idempotency_key"),
        pytest.param({"currency": "EUR"}, None, id="currency_not_usd"),
        pytest.param({"amount": "12.505"}, None, id="amount_third_place"),
        pytest.param({"amount": 12.5}, None, id="amount_not_string"),
        pytest.param({"extra": "x"}, None, id="extra_field"),
    ],
)
def test_c6_malformed_creation_is_validation_failed_and_nothing_written(request, cleanup, case, stand_db, change,
                                                                       headers):
    """M1: the header is required, the body is strict — validation_failed, no row."""
    api = paymock.merchant(request, cleanup)
    reference, key = paymock.unique(case, "merchant_reference"), paymock.unique(case, "idempotency_key")
    body = {**paymock.payment_body(reference), **change}

    response = api.post(paymock.PAYMENTS, json=body, headers={"Idempotency-Key": key} if headers is None else headers)
    a.error(response, "validation")
    assert stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (reference,)) == []


# ---------------------------------------------------------------- M2: the same key is the same payment


def test_c7_repeat_with_the_same_key_replays_the_payment(request, cleanup, case, stand_db):
    """M2: same key, same parameters — the same id and secret, Idempotent-Replayed: true, still one row."""
    api = paymock.merchant(request, cleanup)
    reference, key = paymock.unique(case, "merchant_reference"), paymock.unique(case, "idempotency_key")
    body = paymock.payment_body(reference)
    first = paymock.create(api, body, key)

    with a.db_diff(stand_db, PAYMENTS_BY_KEY, (key,)):
        response = api.post(paymock.PAYMENTS, json=body, headers={"Idempotency-Key": key})
    again = a.status(response, 201)

    assert response.headers.get("Idempotent-Replayed") == "true", f"headers: {dict(response.headers)!r}"
    assert again == first


def test_c8_replay_answers_the_current_state(request, cleanup, case):
    """M2: a repeat after the payment succeeded answers it as it is now, not as it was created."""
    api = paymock.merchant(request, cleanup)
    reference, key = paymock.unique(case, "merchant_reference"), paymock.unique(case, "idempotency_key")
    body = paymock.payment_body(reference)
    first = paymock.create(api, body, key)
    paymock.confirm(paymock.client(request, cleanup), first, paymock.CARD_SUCCESS)

    response = api.post(paymock.PAYMENTS, json=body, headers={"Idempotency-Key": key})
    again = a.status(response, 201)

    assert response.headers.get("Idempotent-Replayed") == "true"
    assert (again["id"], again["client_secret"]) == (first["id"], first["client_secret"])
    assert (again["status"], again["card_last4"]) == ("succeeded", "4242")
    assert again == a.status(api.get(paymock.payment_path(first["id"])), 200)


def test_c9_parallel_creations_with_one_key_make_one_payment(request, cleanup, case, stand_db):
    """M2: two creations racing on one key — both answer the same payment, no 500, one row."""
    reference, key = paymock.unique(case, "merchant_reference"), paymock.unique(case, "idempotency_key")
    body = paymock.payment_body(reference)
    clients = [paymock.merchant(request, cleanup) for _ in range(2)]
    a.status(clients[0].get(paymock.payment_path(uuid.uuid4())), 404)  # the API is there before racing on it
    start = threading.Barrier(len(clients))
    responses: list[Any] = [None] * len(clients)

    def create(index: int, api: Api) -> None:
        start.wait(timeout=10)
        responses[index] = api.post(paymock.PAYMENTS, json=body, headers={"Idempotency-Key": key})

    threads = [threading.Thread(target=create, args=(i, c)) for i, c in enumerate(clients)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    bodies = [a.status(response, 201) for response in responses]
    assert bodies[0]["id"] == bodies[1]["id"], f"two payments for one key: {bodies!r}"
    assert sorted(r.headers.get("Idempotent-Replayed") == "true" for r in responses) == [False, True]
    assert [row["id"] for row in stand_db.all(PAYMENTS_BY_KEY, (key,))] == [uuid.UUID(bodies[0]["id"])]


# ---------------------------------------------------------------- M3: the same key with other parameters


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"amount": "12.51"}, id="other_amount"),
        pytest.param({"merchant_reference": None}, id="other_reference"),
    ],
)
def test_c10_same_key_other_parameters_is_idempotency_key_reused(request, cleanup, case, stand_db, change):
    """M3: the key names one request; another request under it is refused and writes nothing.

    A different currency cannot reach this rule: the only currency the schema admits is USD (validation, c6)."""
    api = paymock.merchant(request, cleanup)
    reference, key = paymock.unique(case, "merchant_reference"), paymock.unique(case, "idempotency_key")
    first = paymock.create(api, paymock.payment_body(reference), key)
    other = {**paymock.payment_body(reference), **change}
    if "merchant_reference" in change:
        other["merchant_reference"] = paymock.unique(case, "merchant_reference")

    with a.db_diff(stand_db, PAYMENTS_BY_KEY, (key,)):
        response = api.post(paymock.PAYMENTS, json=other, headers={"Idempotency-Key": key})
    body = a.error(response, "conflict", code="idempotency_key_reused")

    assert a.field(body, "extra.idempotency_key") == key
    assert stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (other["merchant_reference"],)) == (
        [] if "merchant_reference" in change else stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (reference,))
    )
    assert a.status(api.get(paymock.payment_path(first["id"])), 200) == first


# ---------------------------------------------------------------- M4: the merchant key


AUTH_CASES = [
    pytest.param(None, "api_key_missing", id="no_header"),
    pytest.param("Bearer qa-not-the-key", "api_key_invalid", id="wrong_key"),
    pytest.param("Basic cWE6cWE=", "api_key_invalid", id="basic_scheme"),
]


def _with_authorization(api: Api, value: str | None) -> Api:
    return api if value is None else api.with_headers(Authorization=value)


@pytest.mark.parametrize(("authorization", "code"), AUTH_CASES)
def test_c11_create_needs_the_merchant_key(request, cleanup, case, stand_db, authorization, code):
    """M4: no key, a wrong key, another scheme — 401 with WWW-Authenticate: Bearer, no row."""
    api = _with_authorization(paymock.client(request, cleanup), authorization)
    reference, key = paymock.unique(case, "merchant_reference"), paymock.unique(case, "idempotency_key")

    response = api.post(paymock.PAYMENTS, json=paymock.payment_body(reference), headers={"Idempotency-Key": key})
    a.error(response, "unauthorized", code=code)

    assert response.headers.get("WWW-Authenticate", "").startswith("Bearer"), dict(response.headers)
    assert stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (reference,)) == []


@pytest.mark.parametrize(("authorization", "code"), AUTH_CASES)
@pytest.mark.parametrize("path", [pytest.param("payment", id="get_payment"), pytest.param("events", id="events")])
def test_c12_reads_need_the_merchant_key(request, cleanup, case, authorization, code, path):
    """M4: the payment and the feed are the merchant's — without its key nothing is shown."""
    payment = paymock.new_payment(paymock.merchant(request, cleanup), case)
    api = _with_authorization(paymock.client(request, cleanup), authorization)

    target = paymock.payment_path(payment["id"]) if path == "payment" else paymock.EVENTS
    response = api.get(target)
    body = a.error(response, "unauthorized", code=code)

    assert response.headers.get("WWW-Authenticate", "").startswith("Bearer"), dict(response.headers)
    assert "items" not in body
    assert payment["client_secret"] not in response.text
