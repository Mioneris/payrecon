"""One attempt of a webhook delivery against a moved-on delivery row (scratchpad-paymock-webhooks § Design «Поток» 2-3,
D-0024; S3 code pass, rule N1 and the dispatcher's lease).

- N1: the worker writes an attempt's outcome only if the delivery still waits for that same attempt; otherwise the
  outcome is stale and nothing is written (application/use_cases/deliveries.py `DeliverWebhook`).
- Lease: a leased delivery is not due again until its lease ends (connect 1 s + timeout 2 s + 30 s on the stand), and
  the claim after the lease reaches the worker again (the claim moment is part of the kick's message id).

How the stale outcome is made: the sink's slow mode holds the attempt for 3 s, the stand's sender gives up after 2 s.
While the attempt is in flight the test moves the row's attempt counter on — the state another worker leaves after it
recorded that attempt (a re-claimed lease). Nothing the product asserts is faked: the test seeds the concurrent
writer and reads what the in-flight worker does with its outcome. A real race of two workers needs a receiver slower
than the 33 s lease; the stand has none.
"""

from __future__ import annotations

import time
from datetime import datetime

from qa.kit import assertions as a
from qa.support import paymock, webhooks

DELIVERY_S = 10.0
# The sender's read timeout on the stand (PAYMOCK_WEBHOOK_TIMEOUT_S) plus a margin for the write of the outcome.
OUTCOME_S = 4.0
# Lease on the stand: connect timeout 1 s + timeout 2 s + 30 s (Decisions Log s5); the floor checked is the 30 s margin.
LEASE_FLOOR_S = 30.0
LEASE_S = 33.0

MOVE_ATTEMPT_ON = (
    "UPDATE paymock.webhook_deliveries SET attempt = attempt + 1"
    " WHERE id = %s AND status = 'scheduled' AND attempt = 0 AND last_failure IS NULL"
)


def test_c1_stale_outcome_is_not_written_and_the_next_attempt_waits_for_the_lease(request, cleanup, case, stand_db):
    payment = paymock.new_payment_as(paymock.merchant(request, cleanup), case, webhooks.SINK_SLOW)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])

    first = webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)[0]
    [leased] = paymock.deliveries_of(stand_db, payment["id"])
    moved = stand_db.execute(MOVE_ATTEMPT_ON, (leased["id"],))
    assert moved == 1, f"the outcome of attempt 1 landed before the test moved the row on: {leased!r}"

    # N1: the in-flight attempt times out and its outcome is stale — the row stays as the other writer left it.
    time.sleep(OUTCOME_S)
    [row] = paymock.deliveries_of(stand_db, payment["id"])
    assert (row["status"], row["attempt"], row["last_failure"], row["response_code"]) == ("scheduled", 1, None, None), (
        f"a stale outcome was written: {row!r}"
    )
    assert row["next_attempt_at"] == leased["next_attempt_at"], f"the lease was moved: {leased!r} -> {row!r}"
    lease_end = row["next_attempt_at"]
    assert isinstance(lease_end, datetime)
    assert lease_end.timestamp() - first["received_at"] >= LEASE_FLOOR_S, f"lease too short: {lease_end} vs {first!r}"

    # Lease: no attempt before it ends, then the re-claimed attempt reaches the receiver and its outcome is written.
    second = webhooks.wait_received(event["id"], 2, timeout=LEASE_S + DELIVERY_S)[1]
    gap = second["received_at"] - first["received_at"]
    assert gap >= LEASE_FLOOR_S, f"attempt sent again {gap:.1f}s after the first, before the lease ended"

    def recorded() -> dict:
        [current] = paymock.deliveries_of(stand_db, payment["id"])
        assert (current["attempt"], current["last_failure"]) == (2, "timeout"), current
        return current

    current = a.eventually(recorded, timeout=OUTCOME_S + 2, interval=0.25)
    assert (current["trigger"], current["response_code"], current["delivered_at"]) == ("auto", None, None), current
