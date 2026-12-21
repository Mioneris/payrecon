"""Confirming a payment with a test card from the browser (M5-M10 of scratchpad-paymock-payments § Design; S1: written
before the code).

The confirm entry is public: every confirm here goes through an anonymous client, with only the payment's
client_secret. The order of refusals is schema -> 404 -> 409 status -> 409 expiry -> 422 card -> outcome; an expired
payment answers the expiry, not its status (W15 of scratchpad-paymock-webhooks).
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.support import paymock, webhooks

FAILED_CARDS = [
    pytest.param(paymock.CARD_DECLINED, "card_declined", id="declined"),
    pytest.param(paymock.CARD_INSUFFICIENT_FUNDS, "insufficient_funds", id="insufficient_funds"),
]


def _payment_and_events(stand_db: Any, payment_id: str) -> tuple[Any, list[dict[str, Any]]]:
    pid = uuid.UUID(payment_id)
    return stand_db.one(paymock.PAYMENT_ROW, (pid,)), stand_db.all(paymock.EVENTS_OF, (pid,))


# ---------------------------------------------------------------- M5, M6: the card decides the outcome


def test_c1_success_card_settles_the_payment_with_one_event(request, cleanup, case, stand_db):
    """M5: 4242… — 200 succeeded with card_last4; the row moves, one payment.succeeded event with a new seq."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment(merchant, case)
    pid = uuid.UUID(payment["id"])
    last_seq = stand_db.scalar("SELECT coalesce(max(seq), 0) AS seq FROM paymock.events")

    with (
        a.db_diff(stand_db, paymock.PAYMENT_ROW, (pid,),
                  changed={pid: {"status": "succeeded", "card_last4": "4242", "updated_at": a.ANY}}),
        a.db_diff(stand_db, paymock.EVENTS_OF, (pid,),
                  inserted=[{"payment_id": pid, "type": "payment.succeeded", "seq": a.ANY, "id": a.ANY}]),
    ):
        body = paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)

    assert set(body) == paymock.PUBLIC_PAYMENT_FIELDS, f"PublicPaymentOut fields: {sorted(body)!r}"
    assert (body["id"], body["status"], body["card_last4"], body["failure_code"]) == (
        payment["id"], "succeeded", "4242", None,
    )
    assert (body["amount"], body["currency"], body["expires_at"]) == (
        payment["amount"], payment["currency"], payment["expires_at"],
    )
    _, events = _payment_and_events(stand_db, payment["id"])
    assert events[0]["seq"] > last_seq, f"seq {events[0]['seq']} is not past the feed's end {last_seq}"

    seen = a.status(merchant.get(paymock.payment_path(pid)), 200)
    assert (seen["status"], seen["card_last4"], seen["failure_code"]) == ("succeeded", "4242", None)
    assert paymock.at(seen["updated_at"]) > paymock.at(payment["updated_at"])


@pytest.mark.parametrize(("number", "failure_code"), FAILED_CARDS)
def test_c2_declining_card_fails_the_payment_as_an_outcome(request, cleanup, case, stand_db, number, failure_code):
    """M6: a declining test card is an outcome, not an error — 200 failed with the reason, one payment.failed."""
    payment = paymock.new_payment(paymock.merchant(request, cleanup), case)
    pid = uuid.UUID(payment["id"])

    with (
        a.db_diff(stand_db, paymock.PAYMENT_ROW, (pid,), changed={pid: {
            "status": "failed", "card_last4": number[-4:], "failure_code": failure_code, "updated_at": a.ANY,
        }}),
        a.db_diff(stand_db, paymock.EVENTS_OF, (pid,),
                  inserted=[{"payment_id": pid, "type": "payment.failed", "seq": a.ANY, "id": a.ANY}]),
    ):
        body = paymock.confirm(paymock.client(request, cleanup), payment, number)

    assert set(body) == paymock.PUBLIC_PAYMENT_FIELDS
    assert (body["status"], body["card_last4"], body["failure_code"]) == ("failed", number[-4:], failure_code)


# ---------------------------------------------------------------- M7: only the payment's own secret opens it


@pytest.mark.parametrize("wrong", ["secret", "other_payments_secret", "unknown_payment"])
def test_c3_wrong_secret_or_payment_is_payment_not_found_and_nothing_written(request, cleanup, case, stand_db, wrong):
    """M7: a wrong secret, the secret of another payment, an id that does not exist — all read as absent."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment(merchant, case)
    other = paymock.new_payment(merchant, case)
    target, secret = {
        "secret": (payment["id"], "qa-not-the-secret"),
        "other_payments_secret": (payment["id"], other["client_secret"]),
        "unknown_payment": (str(uuid.uuid4()), payment["client_secret"]),
    }[wrong]
    pid = uuid.UUID(payment["id"])

    with (
        a.db_diff(stand_db, paymock.PAYMENT_ROW, (pid,)),
        a.db_diff(stand_db, "SELECT id FROM paymock.events WHERE payment_id = ANY(%s)",
                  ([pid, uuid.UUID(other["id"]), uuid.UUID(target)],)),
    ):
        response = paymock.client(request, cleanup).post(
            paymock.confirm_path(target), json=paymock.confirm_body(secret, paymock.CARD_SUCCESS)
        )
    body = a.error(response, "not_found", code="payment_not_found")
    assert a.field(body, "extra.payment_id") == target


def test_c4_wrong_secret_on_a_settled_payment_is_still_not_found(request, cleanup, case):
    """M7 before M8: without the secret the payment's state is not disclosed — 404, not 409."""
    payment = paymock.new_payment(paymock.merchant(request, cleanup), case)
    browser = paymock.client(request, cleanup)
    paymock.confirm(browser, payment, paymock.CARD_SUCCESS)

    response = browser.post(paymock.confirm_path(payment["id"]),
                            json=paymock.confirm_body("qa-not-the-secret", paymock.CARD_SUCCESS))
    body = a.error(response, "not_found", code="payment_not_found")
    assert "succeeded" not in response.text, body


# ---------------------------------------------------------------- M8: a settled payment is settled for good


@pytest.mark.parametrize(
    ("first", "status"),
    [pytest.param(paymock.CARD_SUCCESS, "succeeded", id="after_success"),
     pytest.param(paymock.CARD_DECLINED, "failed", id="after_failure")],
)
@pytest.mark.parametrize("second", [pytest.param(paymock.CARD_SUCCESS, id="success_card"),
                                    pytest.param(paymock.CARD_UNKNOWN, id="unknown_card")])
def test_c5_second_confirm_is_payment_status_conflict_and_nothing_written(request, cleanup, case, stand_db, first,
                                                                          status, second):
    """M8: a final payment refuses another confirm naming its status; no row change, no new event. The status is
    checked before the card, so even an unknown card answers the conflict."""
    payment = paymock.new_payment(paymock.merchant(request, cleanup), case)
    browser = paymock.client(request, cleanup)
    paymock.confirm(browser, payment, first)
    pid = uuid.UUID(payment["id"])

    with a.db_diff(stand_db, paymock.PAYMENT_ROW, (pid,)), a.db_diff(stand_db, paymock.EVENTS_OF, (pid,)):
        response = browser.post(paymock.confirm_path(pid), json=paymock.confirm_body(payment["client_secret"], second))
    body = a.error(response, "conflict", code="payment_status_conflict")
    assert a.field(body, "extra.status") == status


# ---------------------------------------------------------------- M9, W15: past its deadline the payment is not paid

# The expiry check runs every 2 s (scratchpad-paymock-webhooks § Design «Поток»): deadline + 4 s at the latest.
EXPIRY_LATENESS_S = 4.0
DELIVERY_S = 10.0


@pytest.mark.parametrize("number", [pytest.param(paymock.CARD_SUCCESS, id="success_card"),
                                    pytest.param(paymock.CARD_UNKNOWN, id="unknown_card")])
def test_c6_expired_payment_is_payment_expired_before_and_after_the_expiry(request, cleanup, case, stand_db, number):
    """M9 rewritten by W15 of scratchpad-paymock-webhooks: once expires_at has come, confirm is refused naming the
    deadline whether the background expiry has run or not. The expiry moves the payment to expired with its one
    payment.expired event; a confirm after it writes nothing — no row change, no event, no delivery. Expiry is
    checked before the card."""
    payment = paymock.new_payment(paymock.merchant(request, cleanup), case)
    pid = uuid.UUID(payment["id"])
    expires_at = paymock.at(payment["expires_at"])
    wait = (expires_at - datetime.now(UTC)).total_seconds() + 0.2
    assert wait < paymock.ttl_s() + 5, f"expires_at {expires_at} is not a stand TTL away"
    time.sleep(max(wait, 0))
    browser = paymock.client(request, cleanup)
    body = paymock.confirm_body(payment["client_secret"], number)

    early = a.error(browser.post(paymock.confirm_path(pid), json=body), "conflict", code="payment_expired")
    assert paymock.at(str(a.field(early, "extra.expires_at"))) == expires_at

    def expired() -> None:
        assert stand_db.scalar("SELECT status FROM paymock.payments WHERE id = %s", (pid,)) == "expired"

    a.eventually(expired, timeout=EXPIRY_LATENESS_S, interval=0.25)
    assert [event["type"] for event in stand_db.all(paymock.EVENTS_OF, (pid,))] == ["payment.expired"]
    webhooks.only_delivery(stand_db, pid, "delivered", timeout=DELIVERY_S)

    with (
        a.db_diff(stand_db, paymock.PAYMENT_ROW, (pid,)),
        a.db_diff(stand_db, paymock.EVENTS_OF, (pid,)),
        a.db_diff(stand_db, paymock.DELIVERIES_OF, (pid,)),
    ):
        late = browser.post(paymock.confirm_path(pid), json=body)
    refused = a.error(late, "conflict", code="payment_expired")
    assert paymock.at(str(a.field(refused, "extra.expires_at"))) == expires_at


# ---------------------------------------------------------------- M10: an unknown card is refused without echoing it


def test_c7_unknown_card_is_card_not_supported_without_the_number(request, cleanup, case, stand_db):
    """M10: a number outside the test table — 422 naming only its last four digits; the payment is untouched."""
    payment = paymock.new_payment(paymock.merchant(request, cleanup), case)
    pid = uuid.UUID(payment["id"])

    with a.db_diff(stand_db, paymock.PAYMENT_ROW, (pid,)), a.db_diff(stand_db, paymock.EVENTS_OF, (pid,)):
        response = paymock.client(request, cleanup).post(
            paymock.confirm_path(pid), json=paymock.confirm_body(payment["client_secret"], paymock.CARD_UNKNOWN)
        )
    body = a.error(response, "business", code="card_not_supported")

    assert a.field(body, "extra") == {"last4": paymock.CARD_UNKNOWN[-4:]}
    assert paymock.CARD_UNKNOWN not in response.text, f"the full card number is echoed: {response.text!r}"


@pytest.mark.parametrize(
    "card",
    [
        pytest.param({"number": "4242-4242-4242-4242"}, id="number_not_digits"),
        pytest.param({"number": "42424242424"}, id="number_too_short"),
        pytest.param({"exp_month": 13}, id="exp_month_13"),
        pytest.param({"exp_year": 1999}, id="exp_year_1999"),
        pytest.param({"cvc": "12"}, id="cvc_too_short"),
    ],
)
def test_c8_malformed_card_is_validation_failed_and_nothing_written(request, cleanup, case, stand_db, card):
    """Schema of confirm: a malformed card is refused before the payment is looked at."""
    payment = paymock.new_payment(paymock.merchant(request, cleanup), case)
    pid = uuid.UUID(payment["id"])
    body = paymock.confirm_body(payment["client_secret"], paymock.CARD_SUCCESS)
    body["card"] = {**body["card"], **card}

    with a.db_diff(stand_db, paymock.PAYMENT_ROW, (pid,)), a.db_diff(stand_db, paymock.EVENTS_OF, (pid,)):
        response = paymock.client(request, cleanup).post(paymock.confirm_path(pid), json=body)
    a.error(response, "validation")
