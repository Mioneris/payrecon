"""The webhook and a run settle the same event at once: one credit, whoever wins (R7 of scratchpad-reconciliation.md
§ Design «Требования для S1»; I4: one settlement step, locks «account → top-up»; S1: written before the code).

Two transactions on one account for sure: the test holds the account row itself (a gate — its own connection,
`FOR NO KEY UPDATE`, as test_order_payment c4) and lets the run and the webhook queue behind it. The run is started
first and waits on the gate; then the webhook. The shop's lock_timeout is 2 s, so the gate opens as soon as both wait.

The webhook is the operator's event as paymock delivers it (`webhooks.event` with the event's real id and payment),
signed with the stand secret and posted by the test: paymock's own delivery is dropped, so it does not come in between.
Another worker's run may queue behind the gate as well or settle the event first; the assertions hold for any order:
exactly one credit, and the top-up names its channel consistently with the journal and the items.
"""

from __future__ import annotations

import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB, stand_dsn
from qa.support import paymock, shop, webhooks
from qa.support import reconciliation as rec

AMOUNT = "25.50"
DELIVERED_S = 15.0
SERVICE_APP = "shop-api"  # the manual run and the webhook both run in the api (bootstrap/container.py)
LOCK_ROW = "SELECT 1 FROM shop.accounts WHERE id = %s FOR NO KEY UPDATE"
# The shop's lock_timeout is 2 s: the webhook must queue within this after the run began to wait.
SECOND_WAITER_S = 1.2


def _behind(stand_db: StandDB, gate_pid: int) -> set[int]:
    """Backends of the api waiting on a lock whose chain of blockers reaches the gate."""
    rows = stand_db.all(
        "SELECT pid, pg_blocking_pids(pid) AS blockers FROM pg_stat_activity"
        " WHERE application_name = %s AND wait_event_type = 'Lock'",
        (SERVICE_APP,),
    )
    behind = {gate_pid}
    while True:
        grown = {row["pid"] for row in rows if set(row["blockers"]) & behind} - behind
        if not grown:
            return behind - {gate_pid}
        behind |= grown


def _await_queue(stand_db: StandDB, gate_pid: int, *, size: int, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(_behind(stand_db, gate_pid)) >= size:
            return
        time.sleep(0.02)
    msg = f"{size} transactions did not queue behind the gate (pid {gate_pid}): {_behind(stand_db, gate_pid)}"
    raise AssertionError(msg)


@pytest.mark.timing
def test_c1_webhook_and_run_at_once_credit_the_top_up_once(api, stand_db, cleanup, case, request):
    """R7: the run and the webhook wait on the account together; one of them credits (`applied` / `recovered`), the
    other finds the top-up final (`late` / `already_applied`): one `topup_credit`, the balance +25.50 once."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    account = shop.own_account(stand_db, cleanup, customer, "0.00")
    client = shop.as_customer(api, customer)
    created = a.status(shop.create_top_up(client, AMOUNT, case.unique("idempotency_key")), 201)
    top_up_id, payment_id = uuid.UUID(created["id"]), uuid.UUID(created["payment_id"])
    paymock.create_rule(paymock.merchant(request, cleanup), mode="drop", payment_id=created["payment_id"], remaining=1)
    paymock.confirm(
        paymock.client(request, cleanup),
        {"id": created["payment_id"], "client_secret": created["client_secret"]},
        paymock.CARD_SUCCESS,
    )
    webhooks.only_delivery(stand_db, payment_id, "dropped", timeout=DELIVERED_S)
    event_id = webhooks.only_event(stand_db, payment_id)["id"]
    _, raw = webhooks.event(
        "payment.succeeded", reference=created["id"], payment_id=payment_id, amount=AMOUNT, event_id=event_id
    )

    gate = psycopg.connect(stand_dsn())
    cleanup.add("the gate connection", gate.close)
    gate.execute(LOCK_ROW, (account,))
    runner, sender = console.with_headers(), api.with_headers()  # one httpx client per thread
    cleanup.add("the runner client", runner.close)
    cleanup.add("the sender client", sender.close)

    with ThreadPoolExecutor(max_workers=2) as pool:
        run_future = pool.submit(rec.reconcile, runner)
        hook_future: Future[Any] | None = None
        try:
            _await_queue(stand_db, gate.info.backend_pid, size=1, timeout=rec.RUN_WAIT_S)
            hook_future = pool.submit(webhooks.post_to_shop, sender, raw, webhooks.sign(raw))
            _await_queue(stand_db, gate.info.backend_pid, size=2, timeout=SECOND_WAITER_S)
        finally:
            gate.commit()
        run = run_future.result(timeout=rec.RUN_WAIT_S)
        hook = hook_future.result(timeout=30) if hook_future is not None else None

    assert hook is not None
    outcome = a.status(hook, 200)["outcome"]
    assert outcome in {"applied", "late"}, outcome
    assert run["status"] in {"succeeded", "failed"}, run

    items = rec.items_of_event(stand_db, event_id)
    recovered = [item for item in items if item["action"] == "recovered"]
    stored = stand_db.one(rec.TOP_UP_RECOVERY, (top_up_id,))
    if outcome == "applied":
        assert stored == {"status": "succeeded", "credited_via": "webhook", "recovered_by_run_id": None}, stored
        assert recovered == [], f"the webhook credited, yet a run recovered: {items!r}"
    else:
        assert len(recovered) == 1, f"the webhook was late, so one run recovered: {items!r}"
        assert stored == {
            "status": "succeeded",
            "credited_via": "reconciliation",
            "recovered_by_run_id": recovered[0]["run_id"],
        }, stored

    entries = stand_db.all(shop.LEDGER_OF, (account,))
    assert [(e["kind"], e["amount"], e["top_up_id"]) for e in entries] == [
        ("topup_credit", Decimal(AMOUNT), top_up_id)
    ], entries
    a.money(stand_db.scalar("SELECT balance FROM shop.accounts WHERE id = %s", (account,)), AMOUNT)
