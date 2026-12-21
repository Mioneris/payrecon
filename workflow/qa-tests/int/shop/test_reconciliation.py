"""The shop reconciles with the operator's event feed: a payment whose webhook never came is recovered by the same
settlement step (I4), a final one is marked, a payment of nobody's is only listed, a late webhook changes nothing
(R1-R5, R8, R10 of scratchpad-reconciliation.md § Design «Требования для S1»; D-0034, D-0035; S1: written before
the code).

Every top-up here is made through the API, so qa-paymock holds its real payment and the event lands in the real feed.
The webhook is kept from the shop by paymock's own failure panel (a `drop` rule on the test's payment) or by the sink's
outage of the test's top-up (D-0035) — nothing is posted to the shop by hand.

The stand is shared: a run started by another worker may settle this test's event first, so the effect of a run is
read by the event id in every run (`rec.settle`, `rec.items_of_event`), never in "my" run. Each test first asserts
`rec.runs_served` — on a stand without the feature it fails there, on behaviour, before anything is seeded.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB
from qa.kit.http import Api
from qa.support import paymock, shop, webhooks
from qa.support import reconciliation as rec

AMOUNT = "25.50"
# Confirm → event → dispatcher tick → sink (→ shop): a few seconds, with room for a loaded machine (test_top_up_flow).
DELIVERED_S = 15.0
# The payment's deadline, the scheduler's lateness (test_expiry) and then the delivery.
EXPIRY_LATENESS_S = 4.0
# Five attempts with pauses of 1 s (x-paymock-merchant), each refused at once by the sink's outage.
ALL_ATTEMPTS_S = 20.0


def _buyer(api: Api, stand_db: StandDB, cleanup: Any, case: Any) -> tuple[Api, uuid.UUID, dict[str, Any]]:
    """A customer of the test's own with an empty account and a pending top-up of 25.50; (client, account, top-up)."""
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    account = shop.own_account(stand_db, cleanup, customer, "0.00")
    client = shop.as_customer(api, customer)
    created = a.status(shop.create_top_up(client, AMOUNT, case.unique("idempotency_key")), 201)
    assert created["status"] == "pending", created
    return client, account, created


def _payment(created: dict[str, Any]) -> dict[str, Any]:
    return {"id": created["payment_id"], "client_secret": created["client_secret"]}


def _confirm(request: pytest.FixtureRequest, cleanup: Any, created: dict[str, Any], number: str) -> None:
    """The buyer's step in paymock: the public confirm with the client_secret the shop handed out."""
    paymock.confirm(paymock.client(request, cleanup), _payment(created), number)


def _drop_webhook(request: pytest.FixtureRequest, cleanup: Any, created: dict[str, Any]) -> None:
    """paymock drops the one delivery of the top-up's payment: the shop never hears of its outcome."""
    paymock.create_rule(paymock.merchant(request, cleanup), mode="drop", payment_id=created["payment_id"], remaining=1)


def _dropped_event(stand_db: StandDB, created: dict[str, Any], event_type: str, *, timeout: float) -> uuid.UUID:
    """The payment's one event, once its delivery was dropped; the shop journaled nothing about it."""
    webhooks.only_delivery(stand_db, created["payment_id"], "dropped", timeout=timeout)
    event = webhooks.only_event(stand_db, created["payment_id"])
    assert event["type"] == event_type, event
    assert stand_db.all(shop.JOURNAL_OF, (event["id"],)) == [], "a dropped event reached the shop"
    return event["id"]


def _view(client: Api, top_up_id: str) -> dict[str, Any]:
    return a.status(client.get(shop.top_up_path(top_up_id)), 200)


def _ledger(stand_db: StandDB, account: uuid.UUID) -> list[tuple[Any, ...]]:
    return [(e["kind"], e["amount"], e["top_up_id"]) for e in stand_db.all(shop.LEDGER_OF, (account,))]


def _credited_once(stand_db: StandDB, client: Api, account: uuid.UUID, top_up_id: str) -> None:
    """One `topup_credit` of 25.50 for the top-up, and the balance is that sum (I1)."""
    assert _ledger(stand_db, account) == [("topup_credit", Decimal(AMOUNT), uuid.UUID(top_up_id))]
    a.money(a.status(client.get(shop.ACCOUNT), 200)["balance"], AMOUNT)


def _only_item(items: list[dict[str, Any]], action: str) -> dict[str, Any]:
    assert [item["action"] for item in items] == [action], f"items of the event: {items!r}"
    return items[0]


def _recovered(  # noqa: PLR0913, PLR0917
    request: pytest.FixtureRequest, api: Api, stand_db: StandDB, cleanup: Any, case: Any, console: Api
) -> tuple[Api, uuid.UUID, dict[str, Any], uuid.UUID, dict[str, Any]]:
    """R1's path up to the recovery: a paid top-up whose webhook was dropped, then manual runs until its event has its
    item; (client, account, top-up, event id, the item)."""
    client, account, created = _buyer(api, stand_db, cleanup, case)
    _drop_webhook(request, cleanup, created)
    _confirm(request, cleanup, created, paymock.CARD_SUCCESS)
    event_id = _dropped_event(stand_db, created, "payment.succeeded", timeout=DELIVERED_S)
    assert _view(client, created["id"])["status"] == "pending"

    rec.reconcile(console)
    item = _only_item(rec.settle(console, stand_db, event_id), "recovered")
    return client, account, created, event_id, item


# ---------------------------------------------------------------- R1: the webhook never came


def test_c1_paid_top_up_without_its_webhook_is_recovered_by_a_manual_run(api, stand_db, cleanup, case, request):
    """R1: the delivery is dropped, the top-up stays `pending`; a manual run credits it through the same settlement
    step: `succeeded` via `reconciliation`, the run that recovered it named on the top-up and on its item, one
    `topup_credit`, the balance +25.50. The panel lists the item; the owner sees the top-up credited."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)

    client, account, created, event_id, item = _recovered(request, api, stand_db, cleanup, case, console)

    top_up_id = uuid.UUID(created["id"])
    assert (item["top_up_id"], item["operator_payment_id"], item["event_type"], item["amount"]) == (
        top_up_id,
        uuid.UUID(created["payment_id"]),
        "payment.succeeded",
        Decimal(AMOUNT),
    ), item
    assert stand_db.one(rec.TOP_UP_RECOVERY, (top_up_id,)) == {
        "status": "succeeded",
        "credited_via": "reconciliation",
        "recovered_by_run_id": item["run_id"],
    }
    _credited_once(stand_db, client, account, created["id"])

    seen = _view(client, created["id"])
    assert (seen["status"], seen["credited_via"]) == ("succeeded", "reconciliation"), seen
    assert seen["credited_at"] is not None, seen

    listed = rec.wait_item(console, str(item["run_id"]), event_id)
    assert listed == {
        "id": str(item["id"]),
        "run_id": str(item["run_id"]),
        "event_id": str(event_id),
        "event_type": "payment.succeeded",
        "operator_payment_id": created["payment_id"],
        "top_up_id": created["id"],
        "amount": AMOUNT,
        "action": "recovered",
        "created_at": a.field(listed, "created_at"),
    }, listed
    run = a.status(console.get(rec.run_path(item["run_id"])), 200)
    assert set(run) == rec.RUN_FIELDS, run
    assert run["status"] in rec.FINAL_STATUSES - {"abandoned"}, run
    assert run["fetched"] >= run["recovered"] >= 1, run


# ---------------------------------------------------------------- R2: the webhook comes after all


def test_c2_webhook_after_the_recovery_is_late_and_changes_no_money(api, stand_db, cleanup, case, request):
    """R2 (R4 of the brief): the operator sends the event again after the run credited it — the shop journals it
    `late` and marks it in the inbox; the top-up, the ledger and the balance are as the run left them."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    client, account, created, event_id, item = _recovered(request, api, stand_db, cleanup, case, console)

    with (
        a.db_diff(stand_db, shop.TOP_UP_ROW, (uuid.UUID(created["id"]),)),
        a.db_diff(stand_db, shop.LEDGER_OF, (account,)),
    ):
        a.status(paymock.merchant(request, cleanup).post(paymock.redeliver_path(event_id)), 202)
        journal = _journaled(stand_db, event_id)

    assert [(row["outcome"], row["signature_ok"]) for row in journal] == [("late", True)], journal
    assert stand_db.all(shop.INBOX_OF, (event_id,)) == [{"id": event_id, "consumer": shop.INBOX_CONSUMER}]
    assert stand_db.one(rec.TOP_UP_RECOVERY, (uuid.UUID(created["id"]),))["recovered_by_run_id"] == item["run_id"]
    _credited_once(stand_db, client, account, created["id"])


def _journaled(stand_db: StandDB, event_id: uuid.UUID) -> list[dict[str, Any]]:
    """The shop's journal of the event, once a request of it was received."""

    def check() -> list[dict[str, Any]]:
        rows = stand_db.all(shop.JOURNAL_OF, (event_id,))
        assert rows, f"event {event_id}: the shop has not journaled it yet"
        return rows

    return a.eventually(check, timeout=DELIVERED_S, interval=0.25)


# ---------------------------------------------------------------- R3: the webhook was in time


def _paid_through_the_webhook(
    request: pytest.FixtureRequest, api: Api, stand_db: StandDB, cleanup: Any, case: Any
) -> tuple[Api, uuid.UUID, dict[str, Any]]:
    """A top-up credited by its webhook. The precondition, not the rule: a run of another worker may read the event in
    the second before the webhook lands and credit it first (that order is R7's) — then a fresh top-up is made."""
    tried = []
    for _ in range(3):
        client, account, created = _buyer(api, stand_db, cleanup, case)
        _confirm(request, cleanup, created, paymock.CARD_SUCCESS)

        def credited(client: Api = client, top_up_id: str = created["id"]) -> dict[str, Any]:
            seen = _view(client, top_up_id)
            assert seen["status"] == "succeeded", seen
            return seen

        seen = a.eventually(credited, timeout=DELIVERED_S, interval=0.25)
        if seen["credited_via"] == "webhook":
            return client, account, created
        tried.append(seen)
    msg = f"no top-up was credited by its webhook in 3 tries: {tried!r}"
    raise AssertionError(msg)


def test_c3_event_the_webhook_already_applied_is_listed_already_applied(api, stand_db, cleanup, case, request):
    """R3: the webhook credited the top-up first; the run reads the event (new to the cursor) and lists it
    `already_applied` — no second credit, the top-up keeps `webhook` and names no run."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    client, account, created = _paid_through_the_webhook(request, api, stand_db, cleanup, case)
    event_id = webhooks.only_event(stand_db, created["payment_id"])["id"]

    with (
        a.db_diff(stand_db, shop.TOP_UP_ROW, (uuid.UUID(created["id"]),)),
        a.db_diff(stand_db, shop.LEDGER_OF, (account,)),
    ):
        items = rec.settle(console, stand_db, event_id)

    assert {item["action"] for item in items} == {"already_applied"}, items
    assert {item["top_up_id"] for item in items} == {uuid.UUID(created["id"])}, items
    assert stand_db.one(rec.TOP_UP_RECOVERY, (uuid.UUID(created["id"]),)) == {
        "status": "succeeded",
        "credited_via": "webhook",
        "recovered_by_run_id": None,
    }
    _credited_once(stand_db, client, account, created["id"])


# ---------------------------------------------------------------- R4: a final outcome without money


def test_c4_declined_payment_without_its_webhook_is_marked_failed(api, stand_db, cleanup, case, request):
    """R4: the card is declined and the delivery dropped; the run closes the top-up `failed` — no entry, no money."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    client, account, created = _buyer(api, stand_db, cleanup, case)
    _drop_webhook(request, cleanup, created)
    _confirm(request, cleanup, created, paymock.CARD_DECLINED)
    event_id = _dropped_event(stand_db, created, "payment.failed", timeout=DELIVERED_S)

    item = _only_item(rec.settle(console, stand_db, event_id), "marked_failed")

    assert item["top_up_id"] == uuid.UUID(created["id"]), item
    assert stand_db.one(rec.TOP_UP_RECOVERY, (uuid.UUID(created["id"]),)) == {
        "status": "failed",
        "credited_via": None,
        "recovered_by_run_id": None,
    }
    assert _ledger(stand_db, account) == []
    a.money(a.status(client.get(shop.ACCOUNT), 200)["balance"], "0.00")


def test_c5_unpaid_payment_without_its_webhook_is_marked_expired(api, stand_db, cleanup, case, request):
    """R4: nobody pays, the payment expires (TTL 5 s on the stand) and the delivery is dropped; the run closes the
    top-up `expired` — no entry, no money."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    client, account, created = _buyer(api, stand_db, cleanup, case)
    _drop_webhook(request, cleanup, created)
    payment = stand_db.one(paymock.PAYMENT_ROW, (uuid.UUID(created["payment_id"]),))
    until_deadline = max((payment["expires_at"] - datetime.now(UTC)).total_seconds(), 0.0)
    event_id = _dropped_event(
        stand_db, created, "payment.expired", timeout=until_deadline + EXPIRY_LATENESS_S + DELIVERED_S
    )

    item = _only_item(rec.settle(console, stand_db, event_id), "marked_expired")

    assert item["top_up_id"] == uuid.UUID(created["id"]), item
    assert stand_db.one(rec.TOP_UP_RECOVERY, (uuid.UUID(created["id"]),)) == {
        "status": "expired",
        "credited_via": None,
        "recovered_by_run_id": None,
    }
    assert _ledger(stand_db, account) == []
    assert _view(client, created["id"])["status"] == "expired"


# ---------------------------------------------------------------- R5: a payment of nobody's


def _paid(request: pytest.FixtureRequest, cleanup: Any, payment: dict[str, Any]) -> uuid.UUID:
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    return uuid.UUID(payment["id"])


def _not_a_reference(request: pytest.FixtureRequest, stand_db: StandDB, cleanup: Any, case: Any) -> uuid.UUID:  # noqa: ARG001
    """A payment whose reference is not a UUID: it names no top-up of the shop."""
    merchant = paymock.merchant(request, cleanup)
    return _paid(request, cleanup, paymock.new_payment_as(merchant, case))


def _reference_of_nobody(request: pytest.FixtureRequest, stand_db: StandDB, cleanup: Any, case: Any) -> uuid.UUID:  # noqa: ARG001
    """A payment whose reference is a UUID no top-up has."""
    merchant = paymock.merchant(request, cleanup)
    body = paymock.payment_body(str(uuid.uuid4()), "12.50")
    return _paid(request, cleanup, paymock.create(merchant, body, paymock.unique(case, "idempotency_key")))


def _another_sum(request: pytest.FixtureRequest, stand_db: StandDB, cleanup: Any, case: Any) -> uuid.UUID:
    """A payment of 12.50 that names a pending top-up of 30.00 holding that very payment: not this top-up's money."""
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    shop.own_account(stand_db, cleanup, customer, "0.00")
    merchant = paymock.merchant(request, cleanup)
    top_up_id = uuid.uuid7()
    payment = paymock.create(
        merchant, paymock.payment_body(str(top_up_id), "12.50"), paymock.unique(case, "idempotency_key")
    )
    shop.seed_top_up(
        stand_db, customer, "30.00", status="pending", payment_id=uuid.UUID(payment["id"]), top_up_id=top_up_id
    )
    return _paid(request, cleanup, payment)


@pytest.mark.parametrize(
    "make_payment",
    [
        pytest.param(_not_a_reference, id="reference_not_a_uuid"),
        pytest.param(_reference_of_nobody, id="no_such_top_up"),
        pytest.param(_another_sum, id="another_sum"),
    ],
)
def test_c6_payment_of_no_top_up_is_listed_unknown_without_effect(stand_db, cleanup, case, request, make_payment):
    """R5: an event the shop cannot settle — no top-up by its reference, or one whose sum is not the payment's — is
    listed `unknown_payment` with no top-up; no top-up moves, no entry is written."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    payment_id = make_payment(request, stand_db, cleanup, case)
    event_id = webhooks.only_event(stand_db, payment_id)["id"]
    top_ups = "SELECT id, status, credited_via, recovered_by_run_id FROM shop.top_ups WHERE operator_payment_id = %s"
    entries = (
        "SELECT e.id FROM shop.ledger_entries e JOIN shop.top_ups t ON t.id = e.top_up_id"
        " WHERE t.operator_payment_id = %s"
    )

    with a.db_diff(stand_db, top_ups, (payment_id,)), a.db_diff(stand_db, entries, (payment_id,)):
        items = rec.settle(console, stand_db, event_id)

    item = _only_item(items, "unknown_payment")
    assert (item["top_up_id"], item["operator_payment_id"], item["event_type"], item["amount"]) == (
        None,
        payment_id,
        "payment.succeeded",
        Decimal("12.50"),
    ), item


# ---------------------------------------------------------------- R8: the shop is down during the delivery


def test_c7_top_up_missed_while_the_shop_was_down_is_recovered_and_its_retry_is_late(
    api, stand_db, cleanup, case, request
):
    """R8 (D-0035): every attempt of the delivery fails while the shop is down for this top-up, the top-up stays
    `pending`; a run recovers it. Back up, the operator's manual retry reaches the shop and is `late` — one credit."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    client, account, created = _buyer(api, stand_db, cleanup, case)
    rec.shop_down_for(created["id"], cleanup)
    _confirm(request, cleanup, created, paymock.CARD_SUCCESS)
    delivery = webhooks.only_delivery(stand_db, created["payment_id"], "failed", timeout=ALL_ATTEMPTS_S)
    assert (delivery["attempt"], delivery["response_code"]) == (webhooks.max_attempts(), 502), delivery
    event_id = delivery["event_id"]
    assert stand_db.all(shop.JOURNAL_OF, (event_id,)) == [], "a delivery reached the shop during its outage"
    assert _view(client, created["id"])["status"] == "pending"

    item = _only_item(rec.settle(console, stand_db, event_id), "recovered")
    assert stand_db.one(rec.TOP_UP_RECOVERY, (uuid.UUID(created["id"]),))["recovered_by_run_id"] == item["run_id"]

    rec.shop_up_for(created["id"])
    a.status(paymock.merchant(request, cleanup).post(paymock.redeliver_path(event_id)), 202)
    journal = _journaled(stand_db, event_id)
    assert [row["outcome"] for row in journal] == ["late"], journal
    _credited_once(stand_db, client, account, created["id"])


# ---------------------------------------------------------------- R10: the overlap writes no repeats


def test_c8_runs_over_the_overlap_list_a_recovered_event_once(api, stand_db, cleanup, case, request):
    """R10: every run re-reads `overlap` events behind the cursor; an event below the run's start that is already
    applied is not listed again — after the recovery, later runs add no item of the event."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    _, _, _, event_id, item = _recovered(request, api, stand_db, cleanup, case, console)
    offset = rec.event_offset(stand_db, event_id)

    # A run past the event: the cursor stands beyond it once a run that read it succeeded. Should the recovering run
    # have failed (another test's gated account), the next runs re-read the event at the cursor and may list it.
    later = []
    for _ in range(5):
        run = rec.succeeded_run(console)
        if run["cursor_from"] > offset:
            later.append(run)
        if len(later) == 2:
            break
    assert len(later) == 2, f"no two succeeded runs started past the event at {offset}: {later!r}"

    items = rec.items_of_event(stand_db, event_id)
    assert [row["id"] for row in items if row["action"] == "recovered"] == [item["id"]], items
    past = {run["id"] for run in later}
    assert [row for row in items if str(row["run_id"]) in past] == [], f"listed again past the cursor: {items!r}"
    assert [row for row in items if row["run_cursor_from"] > offset] == [], f"listed below the cursor: {items!r}"
