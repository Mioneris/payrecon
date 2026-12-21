"""The event feed of paymock (M11, M12 of scratchpad-paymock-payments § Design; D-0017, D-0018; S1: written before the
code).

The feed is shared by every test of the run, so a test never assumes it owns the feed's end: it notes the feed's
total before its own events and looks for them from there on.
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any

import psycopg

from qa.kit import assertions as a
from qa.kit.db import stand_dsn
from qa.kit.http import Api
from qa.support import paymock

WAITING_FOR_FEED_LOCK = (
    "SELECT count(*) AS waiting FROM pg_locks"
    " WHERE locktype = 'advisory' AND NOT granted AND classid = 0 AND objid::bigint = %s AND objsubid = 1"
)


def _ours(items: list[dict[str, Any]], payment_ids: set[str]) -> list[dict[str, Any]]:
    return [item for item in items if item["data"]["object"]["id"] in payment_ids]


# ---------------------------------------------------------------- M11: what an event carries


def test_c1_feed_carries_each_outcome_with_the_payment_after_it(request, cleanup, case, stand_db):
    """M11: in seq order, one event per outcome, `data.object` is the payment after the move, without its secret;
    id and seq are the stored ones."""
    merchant = paymock.merchant(request, cleanup)
    browser = paymock.client(request, cleanup)
    paid = paymock.new_payment(merchant, case)
    declined = paymock.new_payment(merchant, case)
    start = paymock.feed_total(merchant)

    paymock.confirm(browser, paid, paymock.CARD_SUCCESS)
    paymock.confirm(browser, declined, paymock.CARD_DECLINED)
    tail = paymock.feed_tail(merchant, start)

    seqs = [item["seq"] for item in tail]
    assert seqs == sorted(set(seqs)), f"feed is not in strictly ascending seq: {seqs!r}"
    ours = _ours(tail, {paid["id"], declined["id"]})
    assert [(e["type"], e["data"]["object"]["id"]) for e in ours] == [
        ("payment.succeeded", paid["id"]),
        ("payment.failed", declined["id"]),
    ]
    for event, payment in zip(ours, (paid, declined), strict=True):
        assert set(event) == paymock.EVENT_FIELDS, f"EventOut fields: {sorted(event)!r}"
        assert set(event["data"]) == {"object"}, event
        now = a.status(merchant.get(paymock.payment_path(payment["id"])), 200)
        assert event["data"]["object"] == {k: v for k, v in now.items() if k != "client_secret"}
        assert payment["client_secret"] not in str(event)
        stored = stand_db.all(paymock.EVENTS_OF, (uuid.UUID(payment["id"]),))
        assert [(str(row["id"]), row["seq"], row["type"]) for row in stored] == [
            (event["id"], event["seq"], event["type"]),
        ]
        assert paymock.at(event["created_at"]) == stored[0]["created_at"]


# ---------------------------------------------------------------- M12: the feed has no gaps


def test_c2_event_waits_for_the_feed_lock_and_lands_at_the_tail(request, cleanup, case, stand_db):
    """M12 (a): while the feed lock is held elsewhere, a confirm waits and the feed does not show its event; once the
    lock goes, the confirm completes and its event comes after everything the feed showed meanwhile."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment(merchant, case)
    start = paymock.feed_total(merchant)
    holder = psycopg.connect(stand_dsn())
    cleanup.add("feed lock holder", holder.close)
    holder.execute("SELECT pg_advisory_xact_lock(%s)", (paymock.EVENT_FEED_LOCK_KEY,))
    outcome: dict[str, Any] = {}
    browser = paymock.client(request, cleanup)

    def confirm() -> None:
        outcome["response"] = browser.post(
            paymock.confirm_path(payment["id"]),
            json=paymock.confirm_body(payment["client_secret"], paymock.CARD_SUCCESS),
        )

    worker = threading.Thread(target=confirm)
    worker.start()
    try:
        # Held under kit's lock_timeout (2 s): the waiting confirm, and those of parallel tests, must not turn busy.
        deadline = time.monotonic() + 1.2
        while stand_db.scalar(WAITING_FOR_FEED_LOCK, (paymock.EVENT_FEED_LOCK_KEY,)) == 0:
            assert "response" not in outcome, f"confirm did not wait for the feed lock: {outcome['response'].text!r}"
            assert time.monotonic() < deadline, "no confirm is waiting for the feed lock"
            time.sleep(0.02)
        shown = paymock.feed_tail(merchant, start)
        assert _ours(shown, {payment["id"]}) == [], "the feed shows an event whose transaction has not committed"
        assert stand_db.all(paymock.EVENTS_OF, (uuid.UUID(payment["id"]),)) == []
    finally:
        holder.rollback()
        worker.join(timeout=10)

    body = a.status(outcome["response"], 200)
    assert body["status"] == "succeeded"
    tail = paymock.feed_tail(merchant, start)
    ours = _ours(tail, {payment["id"]})
    assert len(ours) == 1, f"event of {payment['id']} in the feed: {ours!r}"
    assert all(ours[0]["seq"] > item["seq"] for item in shown), "the event landed before what the feed already showed"
    assert tail[: len(shown)] == shown, "what the feed showed changed under the reader"


def test_c3_parallel_confirms_and_a_parallel_reader_see_every_event_once(request, cleanup, case):
    """M12 (b): N confirms race while a reader walks the feed by offset — every event is met exactly once, seq only
    grows, and each of the N outcomes is there."""
    n = 8
    merchant = paymock.merchant(request, cleanup)
    payments = [paymock.new_payment(merchant, case) for _ in range(n)]
    ids = {payment["id"] for payment in payments}
    start = paymock.feed_total(merchant)
    go = threading.Barrier(n + 1)
    responses: list[Any] = [None] * n
    seen: list[dict[str, Any]] = []
    browsers = [paymock.client(request, cleanup) for _ in range(n)]
    reader = paymock.merchant(request, cleanup)

    def confirm(index: int, api: Api) -> None:
        go.wait(timeout=10)
        responses[index] = api.post(
            paymock.confirm_path(payments[index]["id"]),
            json=paymock.confirm_body(payments[index]["client_secret"], paymock.CARD_SUCCESS),
        )

    def walk() -> None:
        go.wait(timeout=10)
        offset, deadline = start, time.monotonic() + 30
        while time.monotonic() < deadline and len(_ours(seen, ids)) < n:
            page = paymock.feed_page(reader, 3, offset)["items"]
            seen.extend(page)
            offset += len(page)
            if not page:
                time.sleep(0.01)

    threads = [threading.Thread(target=confirm, args=(i, b)) for i, b in enumerate(browsers)]
    threads.append(threading.Thread(target=walk))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert [a.status(response, 200)["status"] for response in responses] == ["succeeded"] * n
    event_ids = [item["id"] for item in seen]
    assert len(event_ids) == len(set(event_ids)), "the reader met an event twice"
    seqs = [item["seq"] for item in seen]
    assert seqs == sorted(set(seqs)), f"seq does not only grow along the feed: {seqs!r}"
    assert {e["data"]["object"]["id"] for e in _ours(seen, ids)} == ids, "the reader missed an event"
