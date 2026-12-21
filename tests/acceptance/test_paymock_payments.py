"""Payments of the operator mock: S5 — create and confirm with test cards, idempotent create; S6 — a final or an
expired payment refuses a confirm with 409.
"""

import datetime as dt
import time
import uuid

import httpx

SUCCESS_CARD = "4242424242424242"
DECLINE_CARD = "4000000000000002"
# The short-TTL operator runs with PAYMOCK_PAYMENT_TTL_S=2 (D-0022); anything longer means the wrong service.
SHORT_TTL_MAX_S = 10


def _created(client: httpx.Client, headers: dict[str, str]) -> dict:
    response = client.post(
        "/v1/payments",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"amount": "12.50", "currency": "USD", "merchant_reference": str(uuid.uuid4())},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _confirm(paymock: httpx.Client, payment: dict, number: str) -> httpx.Response:
    card = {"number": number, "exp_month": 12, "exp_year": dt.datetime.now(dt.UTC).year + 1, "cvc": "123"}
    return paymock.post(
        f"/v1/payments/{payment['id']}/confirm", json={"client_secret": payment["client_secret"], "card": card}
    )


def test_payment_confirmed_with_test_card_succeeds(paymock: httpx.Client, merchant_headers: dict[str, str]) -> None:
    payment = _created(paymock, merchant_headers)

    confirmed = _confirm(paymock, payment, SUCCESS_CARD)

    assert payment["status"] == "requires_payment"
    assert payment["client_secret"]
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["id"] == payment["id"]
    assert body["status"] == "succeeded"
    assert body["card_last4"] == "4242"
    assert body["failure_code"] is None


def test_payment_with_declined_card_fails(paymock: httpx.Client, merchant_headers: dict[str, str]) -> None:
    payment = _created(paymock, merchant_headers)

    confirmed = _confirm(paymock, payment, DECLINE_CARD)

    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "failed"
    assert confirmed.json()["failure_code"] == "card_declined"


def test_payment_create_is_idempotent(paymock: httpx.Client, merchant_headers: dict[str, str]) -> None:
    key = str(uuid.uuid4())
    body = {"amount": "12.50", "currency": "USD", "merchant_reference": str(uuid.uuid4())}
    headers = {**merchant_headers, "Idempotency-Key": key}

    first = paymock.post("/v1/payments", headers=headers, json=body)
    repeat = paymock.post("/v1/payments", headers=headers, json=body)

    assert first.status_code == 201, first.text
    assert "Idempotent-Replayed" not in first.headers
    assert repeat.status_code == 201, repeat.text
    assert repeat.json()["id"] == first.json()["id"]
    assert repeat.headers["Idempotent-Replayed"] == "true"


def test_confirm_of_final_payment_is_409(paymock: httpx.Client, merchant_headers: dict[str, str]) -> None:
    payment = _created(paymock, merchant_headers)
    assert _confirm(paymock, payment, SUCCESS_CARD).json()["status"] == "succeeded"

    again = _confirm(paymock, payment, SUCCESS_CARD)

    assert again.status_code == 409, again.text
    assert again.json()["code"] == "payment_status_conflict"
    assert again.json()["extra"]["status"] == "succeeded"


def test_confirm_of_expired_payment_is_409(
    paymock: httpx.Client, paymock_short_ttl: httpx.Client, merchant_headers: dict[str, str]
) -> None:
    payment = _created(paymock_short_ttl, merchant_headers)
    expires_at = dt.datetime.fromisoformat(payment["expires_at"])
    ttl = expires_at - dt.datetime.fromisoformat(payment["created_at"])
    assert ttl <= dt.timedelta(seconds=SHORT_TTL_MAX_S), f"not the short-TTL operator: TTL {ttl}"
    time.sleep(max(0.0, (expires_at - dt.datetime.now(dt.UTC)).total_seconds()) + 1)

    late = _confirm(paymock, payment, SUCCESS_CARD)

    assert late.status_code == 409, late.text
    error = late.json()
    # Lazily expired at confirm — payment_expired; already expired by the operator's sweep after 3.2 (D-0024) —
    # a status conflict with "expired". Either way the payment is past its deadline and refused.
    assert error["code"] == "payment_expired" or (
        error["code"] == "payment_status_conflict" and error["extra"]["status"] == "expired"
    ), error
