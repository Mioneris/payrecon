"""A run that could not settle an event ends `failed`, leaves the cursor and loses nothing: the next run recovers the
top-up (scratchpad-reconciliation.md § Design «Application», step 3: `AppError` of an event — WARNING, the event counts
in `fetched`, the run ends `fail(event_failed)`; I2 — the stretch is read again). S3: found by the pass over the code,
the S1 set has no case of it.

The event's settlement is made to fail by the store, not by a fake: the test holds its account row (a gate — its own
connection, `FOR NO KEY UPDATE`, as test_reconciliation_race), the settlement waits on it past the shop's lock_timeout
(2 s) and the unit of work answers `busy`. The gate is taken before the payment is confirmed, so no run of another
worker can credit the top-up first; runs of other workers that reach the event while it is held end `failed` as well,
which their helpers tolerate (`rec.settle`, `rec.succeeded_run`).
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import psycopg
from qa.kit import assertions as a
from qa.kit.db import stand_dsn
from qa.support import paymock, shop, webhooks
from qa.support import reconciliation as rec

AMOUNT = "25.50"
DELIVERED_S = 15.0
LOCK_ROW = "SELECT 1 FROM shop.accounts WHERE id = %s FOR NO KEY UPDATE"
# Another worker's test may push the cursor past the feed on purpose (R9 c3): such a run fails before it reads.
FOREIGN_FAILURES = {"feed_behind_cursor"}
ATTEMPTS = 5


def _run_reaching_the_event(console: Any) -> dict[str, Any]:
    """A manual run of the test's own that read the feed (not one failed at its first page by another test)."""
    seen = []
    for _ in range(ATTEMPTS):
        run = rec.reconcile(console)
        if run["failure"] not in FOREIGN_FAILURES:
            return run
        seen.append(run)
    msg = f"every run failed before reading the feed: {seen!r}"
    raise AssertionError(msg)


def test_c1_event_that_cannot_be_settled_fails_the_run_and_the_next_run_recovers_it(
    api, stand_db, cleanup, case, request
):
    """The settlement of the test's event is `busy`: the manual run answers 201 `failed` / `event_failed`, no
    `cursor_to`, nothing of the event is written (no item, the top-up `pending`, no entry). Once the account is free, a
    later run recovers the top-up: `succeeded` via `reconciliation`, named by that later run, one `topup_credit`."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    account = shop.own_account(stand_db, cleanup, customer, "0.00")
    client = shop.as_customer(api, customer)
    created = a.status(shop.create_top_up(client, AMOUNT, case.unique("idempotency_key")), 201)
    top_up_id, payment_id = uuid.UUID(created["id"]), uuid.UUID(created["payment_id"])
    paymock.create_rule(paymock.merchant(request, cleanup), mode="drop", payment_id=created["payment_id"], remaining=1)

    gate = psycopg.connect(stand_dsn())
    cleanup.add("the gate connection", gate.close)
    gate.execute(LOCK_ROW, (account,))
    try:
        paymock.confirm(
            paymock.client(request, cleanup),
            {"id": created["payment_id"], "client_secret": created["client_secret"]},
            paymock.CARD_SUCCESS,
        )
        webhooks.only_delivery(stand_db, payment_id, "dropped", timeout=DELIVERED_S)
        event_id = webhooks.only_event(stand_db, payment_id)["id"]

        failed = _run_reaching_the_event(console)
    finally:
        gate.rollback()

    assert (failed["status"], failed["failure"], failed["cursor_to"]) == ("failed", "event_failed", None), failed
    assert failed["fetched"] >= 1, failed
    assert failed["finished_at"] is not None, failed
    assert rec.items_of_event(stand_db, event_id) == [], "an event that was not settled got an item"
    assert stand_db.one(rec.TOP_UP_RECOVERY, (top_up_id,)) == {
        "status": "pending",
        "credited_via": None,
        "recovered_by_run_id": None,
    }
    assert stand_db.all(shop.LEDGER_OF, (account,)) == []

    items = rec.settle(console, stand_db, event_id)

    assert [item["action"] for item in items] == ["recovered"], items
    recovered_by = items[0]["run_id"]
    assert str(recovered_by) != failed["id"], "the failed run wrote the recovery"
    assert stand_db.one(rec.TOP_UP_RECOVERY, (top_up_id,)) == {
        "status": "succeeded",
        "credited_via": "reconciliation",
        "recovered_by_run_id": recovered_by,
    }
    entries = stand_db.all(shop.LEDGER_OF, (account,))
    assert [(e["kind"], e["amount"], e["top_up_id"]) for e in entries] == [
        ("topup_credit", Decimal(AMOUNT), top_up_id)
    ], entries
    a.money(stand_db.scalar("SELECT balance FROM shop.accounts WHERE id = %s", (account,)), AMOUNT)
