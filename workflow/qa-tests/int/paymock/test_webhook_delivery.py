"""Webhooks of paymock on the wire: one delivery per event, the signature and the body, retries against a receiver
that fails (W1, W2, W7, W8, W17 of scratchpad-paymock-webhooks § Design; D-0024; S1: written before the code).

The receiver is the stand's `qa-webhook-sink`; its answer is chosen by the test's own payment (marker in
merchant_reference), so the tests run in parallel without sharing a mode. Effects are read twice: what the sink got
(the merchant's side) and the row of `paymock.webhook_deliveries` (the operator's side). The sink is read first: until
the code exists the receiver gets nothing, and that is the red.
"""

from __future__ import annotations

import itertools
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.support import paymock, webhooks

# The dispatcher runs every second (§ Design «Поток»): a delivery lands within a few seconds.
DELIVERY_S = 10.0
# Five attempts with 1 s pauses on the stand, a dispatcher tick between them.
RETRIES_S = 30.0
# Five attempts that each wait the stand timeout (2 s) of the sink's slow mode (3 s).
SLOW_RETRIES_S = 60.0
BURST = 50
BURST_S = 30.0

DELIVERIES_OF_PAYMENTS = (
    "SELECT d.id, d.event_id, d.trigger, d.status, e.payment_id FROM paymock.webhook_deliveries d"
    " JOIN paymock.events e ON e.id = d.event_id WHERE e.payment_id = ANY(%s)"
)


# ---------------------------------------------------------------- W1: one delivery per event, by default


@pytest.mark.parametrize(
    ("number", "event_type"),
    [
        pytest.param(paymock.CARD_SUCCESS, "payment.succeeded", id="succeeded"),
        pytest.param(paymock.CARD_DECLINED, "payment.failed", id="failed"),
    ],
)
def test_c1_outcome_is_delivered_once_without_a_rule(request, cleanup, case, stand_db, number, event_type):  # noqa: PLR0913, PLR0917
    """W1: the event of an outcome gets exactly one auto delivery with no fault; the receiver gets one POST and the
    delivery ends delivered after one attempt with 200."""
    payment = paymock.new_payment_as(paymock.merchant(request, cleanup), case)
    paymock.confirm(paymock.client(request, cleanup), payment, number)
    event = webhooks.only_event(stand_db, payment["id"])
    assert event["type"] == event_type

    (got,) = webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)
    assert got["path"] == "/hooks", got["path"]

    row = webhooks.only_delivery(stand_db, payment["id"], "delivered", timeout=DELIVERY_S)
    assert (row["event_id"], row["trigger"], row["fault"], row["fault_rule_id"]) == (event["id"], "auto", None, None)
    assert (row["attempt"], row["response_code"], row["last_failure"], row["next_attempt_at"]) == (1, 200, None, None)
    assert row["delivered_at"] is not None, row
    assert row["delivered_at"] >= event["created_at"], row

    time.sleep(1.5)
    assert len(webhooks.received(event["id"])) == 1, "a delivered event was sent again"


# ---------------------------------------------------------------- W2: signature and body


def test_c2_delivery_is_signed_and_its_body_is_the_feed_event(request, cleanup, case, stand_db):
    """W2: `Paymock-Signature` is HMAC-SHA256 of `{t}.` + the raw body with the merchant secret, `t` is the moment of
    the attempt; `Paymock-Event-Id` names the event; the body is the feed's item of that event, without the secret."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    start = paymock.feed_total(merchant)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])

    (got,) = webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)

    headers = got["headers"]
    assert headers.get("content-type", "").startswith("application/json"), headers
    assert headers.get(webhooks.EVENT_ID_HEADER) == str(event["id"]), headers
    assert headers.get("x-correlation-id"), headers
    timestamp = webhooks.signed(got)
    assert abs(timestamp - got["received_at"]) <= 5, f"t={timestamp} is not the attempt's moment {got['received_at']}"

    body = json.loads(got["raw"])
    in_feed = [item for item in paymock.feed_tail(merchant, start) if item["id"] == str(event["id"])]
    assert len(in_feed) == 1, f"event {event['id']} not in the feed tail"
    assert body == in_feed[0]
    assert payment["client_secret"] not in got["raw"].decode()


# ---------------------------------------------------------------- W7, W8: a receiver that fails


@pytest.mark.parametrize(
    ("marker", "timeout", "failure", "code"),
    [
        pytest.param(webhooks.SINK_UNAVAILABLE, RETRIES_S, "http_status", 503, id="http_503"),
        pytest.param(webhooks.SINK_SLOW, SLOW_RETRIES_S, "timeout", None, id="timeout"),
    ],
)
def test_c3_failing_receiver_gets_every_attempt_then_the_delivery_fails(  # noqa: PLR0913, PLR0917
    request, cleanup, case, stand_db, marker, timeout, failure, code
):
    """W7, W8: the receiver gets max_attempts POSTs of the event, each signed anew, no earlier than the pauses
    allow; then the delivery is failed with the last failure and nothing more is sent."""
    payment = paymock.new_payment_as(paymock.merchant(request, cleanup), case, marker)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])
    attempts, pauses = webhooks.max_attempts(), webhooks.retry_delays()

    got = webhooks.wait_received(event["id"], attempts, timeout=timeout)

    stamps = [webhooks.signed(item) for item in got]
    assert stamps == sorted(stamps), f"signature timestamps go back: {stamps!r}"
    gaps = [later["received_at"] - earlier["received_at"] for earlier, later in itertools.pairwise(got)]
    assert all(gap >= pause for gap, pause in zip(gaps, pauses, strict=True)), f"gaps {gaps!r} vs pauses {pauses!r}"

    row = webhooks.only_delivery(stand_db, payment["id"], "failed", timeout=DELIVERY_S)
    assert (row["trigger"], row["fault"], row["attempt"]) == ("auto", None, attempts), row
    assert (row["last_failure"], row["response_code"]) == (failure, code), row
    assert (row["next_attempt_at"], row["delivered_at"]) == (None, None), row

    time.sleep(max(pauses) + 1.5)
    assert len(webhooks.received(event["id"])) == attempts, "a failed delivery was attempted again"


# ---------------------------------------------------------------- W17: a burst


def test_c4_burst_of_outcomes_delivers_each_event_exactly_once(request, cleanup, case, stand_db):
    """W17: 50 parallel confirms — each event gets one auto delivery, all delivered, each received exactly once."""

    def pay(_: int) -> uuid.UUID:
        payment = paymock.new_payment_as(paymock.merchant(request, cleanup), case)
        paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
        return uuid.UUID(payment["id"])

    with ThreadPoolExecutor(max_workers=10) as pool:
        payment_ids = list(pool.map(pay, range(BURST)))
    events = {pid: webhooks.only_event(stand_db, str(pid)) for pid in payment_ids}

    def all_received() -> None:
        missing = [pid for pid, event in events.items() if not webhooks.received(event["id"])]
        assert not missing, f"{len(missing)} of {BURST} events not received yet"

    a.eventually(all_received, timeout=BURST_S, interval=0.5)

    def all_delivered() -> list[dict[str, Any]]:
        rows = stand_db.all(DELIVERIES_OF_PAYMENTS, (payment_ids,))
        assert len(rows) == BURST, f"{len(rows)} deliveries for {BURST} events"
        assert {row["status"] for row in rows} == {"delivered"}, sorted({row["status"] for row in rows})
        return rows

    rows = a.eventually(all_delivered, timeout=BURST_S, interval=0.5)
    a.exactly([row["event_id"] for row in rows], [event["id"] for event in events.values()])
    assert {row["trigger"] for row in rows} == {"auto"}
    for event in events.values():
        assert len(webhooks.received(event["id"])) == 1, f"event {event['id']} received more than once"
