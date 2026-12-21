"""Expiry of an unpaid payment by the background check of paymock and the one outcome of a payment (W13, W14, W16
of scratchpad-paymock-webhooks § Design; D-0024; S1: written before the code).

The stand TTL is 5 s and the check runs every 2 s: an unpaid payment is expired no later than its deadline + 4 s.
The effect is waited for through the same reads a client has (the payment by the merchant key) and the stand database.
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from qa.kit import assertions as a
from qa.support import paymock, webhooks

# Deadline + the check's period (2 s) + the transaction: the bound of W13.
EXPIRY_LATENESS_S = 4.0
DELIVERY_S = 10.0
RACES = 5
# Moments of the confirm around the deadline, seconds.
RACE_OFFSETS = [-0.3, -0.1, 0.0, 0.1, 0.3]


def _seconds_until(moment: datetime) -> float:
    return (moment - datetime.now(UTC)).total_seconds()


def _status(merchant: Any, payment_id: str) -> str:
    return a.status(merchant.get(paymock.payment_path(payment_id)), 200)["status"]


# ---------------------------------------------------------------- W13: an unpaid payment expires


def test_c1_unpaid_payment_expires_with_one_event_that_is_delivered(request, cleanup, case, stand_db):
    """W13: by deadline + 4 s the payment is expired, updated no earlier than its deadline; one payment.expired
    event, delivered to the receiver."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    expires_at = paymock.at(payment["expires_at"])
    assert _seconds_until(expires_at) < paymock.ttl_s() + 5, f"expires_at {expires_at} is not a stand TTL away"

    def expired() -> None:
        assert _status(merchant, payment["id"]) == "expired"

    a.eventually(expired, timeout=max(_seconds_until(expires_at) + EXPIRY_LATENESS_S, 0.5), interval=0.25)

    row = stand_db.one(paymock.PAYMENT_ROW, (uuid.UUID(payment["id"]),))
    assert row["status"] == "expired"
    assert row["updated_at"] >= expires_at, f"updated_at {row['updated_at']} before the deadline {expires_at}"
    event = webhooks.only_event(stand_db, payment["id"])
    assert event["type"] == "payment.expired"

    (got,) = webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)
    webhooks.signed(got)
    delivery = webhooks.only_delivery(stand_db, payment["id"], "delivered", timeout=DELIVERY_S)
    assert (delivery["event_id"], delivery["trigger"], delivery["fault"]) == (event["id"], "auto", None)


# ---------------------------------------------------------------- W14: a paid payment does not expire


def test_c2_paid_payment_is_left_alone_after_its_deadline(request, cleanup, case, stand_db):
    """W14: paid before the deadline — after deadline + 4 s still succeeded with its one event, delivered once."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    expires_at = paymock.at(payment["expires_at"])

    time.sleep(max(_seconds_until(expires_at) + EXPIRY_LATENESS_S, 0))

    assert _status(merchant, payment["id"]) == "succeeded"
    event = webhooks.only_event(stand_db, payment["id"])
    assert event["type"] == "payment.succeeded"
    webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)
    delivery = webhooks.only_delivery(stand_db, payment["id"], "delivered", timeout=DELIVERY_S)
    assert delivery["event_id"] == event["id"]


# ---------------------------------------------------------------- W16: one outcome per payment


def test_c3_confirm_racing_the_expiry_leaves_one_outcome_and_one_delivery(request, cleanup, case, stand_db):
    """W16: confirms sent around the deadline while the expiry check runs — each payment ends with exactly one
    outcome agreeing with the confirm's answer (200 succeeded or 409 payment_expired → expired), one event of that
    outcome and one auto delivery of it."""
    merchant = paymock.merchant(request, cleanup)
    payments = [paymock.new_payment_as(merchant, case) for _ in range(RACES)]
    responses: dict[str, Any] = {}
    lock = threading.Lock()

    def confirm_at(payment: dict[str, Any], offset: float, browser: Any) -> None:
        time.sleep(max(_seconds_until(paymock.at(payment["expires_at"])) + offset, 0))
        response = browser.post(
            paymock.confirm_path(payment["id"]),
            json=paymock.confirm_body(payment["client_secret"], paymock.CARD_SUCCESS),
        )
        with lock:
            responses[payment["id"]] = response

    threads = [
        threading.Thread(target=confirm_at, args=(payment, offset, paymock.client(request, cleanup)))
        for payment, offset in zip(payments, RACE_OFFSETS, strict=True)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(responses) == RACES, f"{len(responses)} of {RACES} confirms answered"
    answers = {payment_id: response.status_code for payment_id, response in responses.items()}
    assert set(answers.values()) <= {200, 409}, {pid: r.text for pid, r in responses.items()}
    for response in responses.values():
        if response.status_code == 409:
            a.error(response, "conflict", code="payment_expired")

    latest = max(paymock.at(payment["expires_at"]) for payment in payments)
    time.sleep(max(_seconds_until(latest) + EXPIRY_LATENESS_S, 0))
    for payment in payments:
        outcome = "succeeded" if answers[payment["id"]] == 200 else "expired"
        assert _status(merchant, payment["id"]) == outcome, f"payment {payment['id']} answered {answers[payment['id']]}"
        event = webhooks.only_event(stand_db, payment["id"])
        assert event["type"] == f"payment.{outcome}"
        delivery = webhooks.only_delivery(stand_db, payment["id"], "delivered", timeout=DELIVERY_S)
        assert (delivery["event_id"], delivery["trigger"]) == (event["id"], "auto")
        assert len(webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)) == 1
