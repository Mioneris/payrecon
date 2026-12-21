"""Runs of the reconciliation as such: one at a time, the cursor, the schedule, the panel's access and lists, the
purge of the inbox, the rules the database keeps (R6, R9, R12, R14-R16, R18 of scratchpad-reconciliation.md § Design
«Требования для S1»; D-0033, D-0034, D-0030; S1: written before the code).

The run mutex and the cursor are one per shop, shared by the xdist workers. A test that writes a `running` row holds
every other run off, so it holds it for a request or two (`rec.hold_mutex`); the cursor is moved by hand in one test
only (c3), which puts it back. Runs are kept; rows a test writes straight to the store go in its cleanup.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB
from qa.kit.http import Api
from qa.support import paymock, shop, webhooks
from qa.support import reconciliation as rec

STALE_BY = timedelta(minutes=10)  # twice the stand's lease of 300 s
CURSOR_SHIFT = 1000
# A schedule tick of the stand runs when its scheduler starts (SHOP_RECONCILIATION_INTERVAL_S=3600).
SCHEDULED_S = 30.0
# The stand purges the inbox every 2 s (SHOP_INBOX_PURGE_INTERVAL_S), keeping 14 days (SHOP_INBOX_RETENTION_DAYS).
PURGED_S = 20.0
RETENTION = timedelta(days=14)


# ---------------------------------------------------------------- R6: one run at a time


def test_c1_live_run_refuses_a_second_one_and_nothing_is_written(stand_db, cleanup, request):
    """R6: while a run is `running` (and not stale) a manual start is 409 `reconciliation_in_progress` naming it; no run
    is written and the live one is left as it is."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    since = datetime.now(UTC) - timedelta(seconds=1)

    with rec.hold_mutex(stand_db, cleanup) as held, a.db_diff(stand_db, rec.RUNS_SINCE, (since,)):
        body = a.error(console.post(rec.RUNS), "conflict", code="reconciliation_in_progress")

    assert a.field(body, "extra") == {"run_id": str(held)}, body


def test_c2_stale_run_is_abandoned_and_a_new_one_runs(stand_db, cleanup, request):
    """R6: a `running` row older than the lease is a run that died; the next start abandons it (final, with its end)
    and runs."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    stale = rec.insert_running(stand_db, started_at=datetime.now(UTC) - STALE_BY)
    cleanup.add(
        f"stale run {stale}",
        lambda: stand_db.execute("DELETE FROM shop.reconciliation_runs WHERE id = %s AND status = 'running'", (stale,)),
    )

    run = rec.reconcile(console)

    assert run["id"] != str(stale), run
    row = stand_db.one(rec.RUN_ROW, (stale,))
    assert (row["status"], row["cursor_to"], row["failure"]) == ("abandoned", None, None), row
    assert row["finished_at"] is not None, row
    seen = a.status(console.get(rec.run_path(stale)), 200)
    assert (seen["status"], seen["trigger"]) == ("abandoned", "manual"), seen


# ---------------------------------------------------------------- R9: the cursor


CURSOR_AND_TOP = (
    "SELECT c.position,"
    " (SELECT coalesce(max(cursor_to), 0) FROM shop.reconciliation_runs WHERE status = 'succeeded') AS top"
    " FROM shop.reconciliation_cursor c WHERE c.id = 1"
)
TOP_BEFORE = (
    "SELECT coalesce(max(cursor_to), 0) FROM shop.reconciliation_runs"
    " WHERE status = 'succeeded' AND finished_at <= %s AND id <> %s"
)


@pytest.mark.timing
def test_c3_cursor_follows_succeeded_runs_and_stays_when_the_feed_is_behind(stand_db, cleanup, request):
    """R9: a succeeded run starts where the last succeeded one ended and leaves the cursor at its own end; a cursor
    beyond the end of the feed fails the run `feed_behind_cursor` and is not moved."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)

    run = rec.succeeded_run(console)
    assert run["cursor_to"] >= run["cursor_from"] >= 0, run
    assert run["fetched"] >= run["recovered"] >= 0, run
    started = paymock.at(run["started_at"])
    assert run["cursor_from"] == stand_db.scalar(TOP_BEFORE, (started, uuid.UUID(run["id"]))), run
    snapshot = stand_db.one(CURSOR_AND_TOP)
    assert snapshot["position"] == snapshot["top"] >= run["cursor_to"], snapshot
    assert a.status(console.get(rec.run_path(run["id"])), 200) == run

    # The feed behind the cursor: the cursor is set past the feed's end by hand and put back right after.
    beyond = paymock.feed_total(paymock.merchant(request, cleanup)) + CURSOR_SHIFT
    saved = stand_db.scalar(rec.CURSOR)
    restored = []

    def restore() -> None:
        if not restored:
            restored.append(True)
            stand_db.execute(
                "UPDATE shop.reconciliation_cursor SET position = GREATEST(%s, (SELECT coalesce(max(cursor_to), 0)"
                " FROM shop.reconciliation_runs WHERE status = 'succeeded')) WHERE id = 1",
                (saved,),
            )

    cleanup.add("the reconciliation cursor", restore)
    stand_db.execute("UPDATE shop.reconciliation_cursor SET position = %s WHERE id = 1", (beyond,))

    behind = rec.reconcile(console)
    position = stand_db.scalar(rec.CURSOR)
    restore()

    assert (behind["status"], behind["failure"], behind["cursor_from"], behind["cursor_to"]) == (
        "failed",
        "feed_behind_cursor",
        beyond,
        None,
    ), behind
    assert (behind["fetched"], behind["recovered"]) == (0, 0), behind
    assert behind["finished_at"] is not None, behind
    assert position == beyond, f"a failed run moved the cursor: {position} != {beyond}"


# ---------------------------------------------------------------- R12: the schedule


def test_c4_schedule_runs_the_reconciliation_by_itself(cleanup, request):
    """R12: nobody calls the panel — the shop's scheduler starts runs of its own (the first tick at its start)."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)

    def scheduled() -> dict[str, Any]:
        runs = shop.walk(console, rec.RUNS, limit=100)
        found = [run for run in runs if run["trigger"] == "schedule" and run["status"] == "succeeded"]
        assert found, f"no succeeded run of the schedule among {len(runs)} runs"
        return found[0]

    run = a.eventually(scheduled, timeout=SCHEDULED_S, interval=1.0)
    assert set(run) == rec.RUN_FIELDS, run
    assert run["cursor_to"] is not None, run
    assert run["finished_at"] is not None, run


# ---------------------------------------------------------------- R14: the panel's key


SOME_RUN = uuid.UUID("0193f000-0000-7000-8000-00000000ffff")  # no run has it: the key is checked before the lookup


def _callers(api: Api, cleanup: Any) -> dict[str, tuple[Api, str]]:
    """Who knocks without the panel key, and the code the shop answers each with (D-0033)."""
    anonymous = api.anonymous()
    callers = {
        "no_header": (anonymous, "api_key_missing"),
        "another_key": (anonymous.as_token(rec.panel_key()[::-1]), "api_key_invalid"),
        "basic_scheme": (anonymous.with_headers(Authorization=f"Basic {rec.panel_key()}"), "api_key_invalid"),
        "buyer_token": (shop.as_customer(api, shop.ANNA), "api_key_invalid"),
    }
    for who, (caller, _) in callers.items():
        cleanup.add(f"caller {who}", caller.close)
    return callers


def _refused(response: Any, code: str) -> None:
    a.error(response, "unauthorized", code=code)
    assert response.headers.get("www-authenticate", "").startswith("Bearer"), dict(response.headers)


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(rec.RUNS, id="list_runs"),
        pytest.param(rec.run_path(SOME_RUN), id="get_run"),
        pytest.param(rec.items_path(SOME_RUN), id="list_items"),
    ],
)
def test_c5_panel_reads_need_the_panel_key(api, cleanup, request, path):
    """R14: without the key, with another key, another scheme or a buyer's token — 401 with `WWW-Authenticate:
    Bearer`, before the run is looked up."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)

    for caller, code in _callers(api, cleanup).values():
        _refused(caller.get(path), code)


def test_c6_manual_start_needs_the_panel_key_and_writes_nothing(api, stand_db, cleanup, request):
    """R14: a start without the right key is 401 and starts no run. The mutex is held meanwhile, so no other worker's
    run lands in the slice of the runs."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    callers = _callers(api, cleanup)
    since = datetime.now(UTC) - timedelta(seconds=1)

    with rec.hold_mutex(stand_db, cleanup), a.db_diff(stand_db, rec.RUNS_SINCE, (since,)):
        for caller, code in callers.values():
            _refused(caller.post(rec.RUNS), code)


# ---------------------------------------------------------------- R15: the panel's lists


def _newest_first(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda run: (paymock.at(run["started_at"]), uuid.UUID(run["id"])), reverse=True)


def test_c7_runs_are_listed_newest_first_in_the_page_envelope(cleanup, request):
    """R15: `{items, total, limit, offset}`, runs by `started_at` then `id`, newest first; one run reads as listed."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    rec.reconcile(console)
    rec.reconcile(console)

    body = shop.page(console, rec.RUNS, limit=10, offset=0)
    runs = body["items"]
    assert len(runs) >= 2, body
    assert body["total"] >= len(runs), body
    assert all(set(run) == rec.RUN_FIELDS for run in runs), runs
    assert runs == _newest_first(runs), [(run["started_at"], run["id"]) for run in runs]
    assert a.status(console.get(rec.run_path(runs[-1]["id"])), 200) == runs[-1]


def test_c8_items_are_listed_in_order_and_filtered_by_action(cleanup, case, request, stand_db):
    """R15: the items of a run, in the order they were written (`id` ascending), in the page envelope; `action` keeps
    only its own kind."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event_id = webhooks.only_event(stand_db, payment["id"])["id"]
    (item,) = rec.settle(console, stand_db, event_id)
    run_id = str(item["run_id"])

    everything = shop.walk(console, rec.items_path(run_id), limit=100)
    assert [listed["id"] for listed in everything] == sorted(listed["id"] for listed in everything), everything
    assert all(set(listed) == rec.ITEM_FIELDS for listed in everything), everything
    assert {listed["run_id"] for listed in everything} == {run_id}, everything
    assert str(item["id"]) in {listed["id"] for listed in everything}

    unknown = shop.walk(console, f"{rec.items_path(run_id)}?action=unknown_payment", limit=100)
    assert {listed["action"] for listed in unknown} == {"unknown_payment"}, unknown
    assert str(item["id"]) in {listed["id"] for listed in unknown}
    recovered = shop.walk(console, f"{rec.items_path(run_id)}?action=recovered", limit=100)
    assert [listed for listed in everything if listed["action"] == "recovered"] == recovered


@pytest.mark.parametrize(
    ("of_items", "params"),
    [
        pytest.param(False, {"limit": 0, "offset": 0}, id="runs_limit_zero"),
        pytest.param(False, {"limit": 10, "offset": -1}, id="runs_negative_offset"),
        pytest.param(True, {"limit": 0, "offset": 0}, id="items_limit_zero"),
        pytest.param(True, {"action": "refunded"}, id="items_unknown_action"),
    ],
)
def test_c9_bad_list_parameters_are_validation_failed(cleanup, request, of_items, params):
    """R15: a page of zero, a negative offset, an action out of the set — 422 `validation_failed`."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)
    path = rec.items_path(shop.page(console, rec.RUNS, limit=1, offset=0)["items"][0]["id"]) if of_items else rec.RUNS

    a.error(console.get(path, params=params), "validation")


@pytest.mark.parametrize("path", [pytest.param(rec.run_path, id="run"), pytest.param(rec.items_path, id="its_items")])
def test_c10_run_that_does_not_exist_is_not_found(cleanup, request, path):
    """R15: a run id no run has — 404 `reconciliation_run_not_found`, for the run and for its items."""
    console = rec.panel(request, cleanup)
    rec.runs_served(console)

    a.error(console.get(path(uuid.uuid7())), "not_found", code="reconciliation_run_not_found")


# ---------------------------------------------------------------- R16: the purge of the inbox


INSERT_MARK = "INSERT INTO shop.inbox (consumer, event_id, received_at) VALUES (%s, %s, %s)"


def test_c11_inbox_marks_older_than_the_retention_are_purged(stand_db, cleanup):
    """R16 (D-0030): the shop's worker deletes inbox marks older than 14 days; a mark inside the retention stays."""
    now = datetime.now(UTC)
    old, kept = uuid.uuid4(), uuid.uuid4()
    for event_id in (old, kept):
        cleanup.add(
            f"inbox mark {event_id}",
            lambda event_id=event_id: stand_db.execute("DELETE FROM shop.inbox WHERE event_id = %s", (event_id,)),
        )
    stand_db.execute(INSERT_MARK, (shop.INBOX_CONSUMER, old, now - RETENTION - timedelta(days=1)))
    stand_db.execute(INSERT_MARK, (shop.INBOX_CONSUMER, kept, now - RETENTION + timedelta(days=1)))

    def purged() -> None:
        assert stand_db.all(shop.INBOX_OF, (old,)) == [], f"mark {old} of 15 days ago is still in the inbox"

    a.eventually(purged, timeout=PURGED_S, interval=0.5)
    assert stand_db.all(shop.INBOX_OF, (kept,)) == [{"id": kept, "consumer": shop.INBOX_CONSUMER}]


# ---------------------------------------------------------------- R18: what the database keeps by itself


def _refused_by(error: type[psycopg.Error], stand_db: StandDB, sql: str, params: Any, *, table: str) -> str:
    """The row is refused by a constraint of `table`; returns the constraint's name."""
    with pytest.raises(error) as refused:
        stand_db.execute(sql, params)
    assert refused.value.diag.table_name == table, f"refused by {refused.value.diag.table_name}: {refused.value}"
    return refused.value.diag.constraint_name or ""


def _tables_declared(stand_db: StandDB) -> None:
    """The first assertion of a constraint test: the revision made the tables (on a stand without it the test fails
    here, on an assertion, before a row is written)."""
    tables = stand_db.one(
        "SELECT to_regclass('shop.reconciliation_runs') IS NOT NULL AS runs,"
        " to_regclass('shop.reconciliation_items') IS NOT NULL AS items,"
        " to_regclass('shop.reconciliation_cursor') IS NOT NULL AS cursor"
    )
    assert tables == {"runs": True, "items": True, "cursor": True}, tables


INSERT_FINISHED_RUN = (
    "INSERT INTO shop.reconciliation_runs"
    " (id, trigger, status, cursor_from, cursor_to, fetched, recovered, failure, started_at, finished_at)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now(), %s)"
)
INSERT_TOP_UP = (
    "INSERT INTO shop.top_ups (id, customer_id, idempotency_key, amount, status, operator_payment_id, credited_via,"
    " credited_at, recovered_by_run_id, created_at, updated_at)"
    " VALUES (%s, %s, %s, 25.50, 'succeeded', %s, %s, now(), %s, now(), now())"
)
INSERT_ITEM = (
    "INSERT INTO shop.reconciliation_items"
    " (id, run_id, event_id, event_type, operator_payment_id, top_up_id, amount, action, created_at)"
    " VALUES (%s, %s, %s, 'payment.succeeded', %s, %s, 25.50, %s, now())"
)


def _own_run(stand_db: StandDB, cleanup: Any) -> uuid.UUID:
    """A finished run the store accepts: `failed`, so the cursor chain of the shop's runs (c3) is not touched. Register
    it before the customer: cleanup is LIFO, and the customer's top-ups reference the run."""
    run_id = uuid.uuid7()
    stand_db.execute(
        INSERT_FINISHED_RUN, (run_id, "manual", "failed", 0, None, 0, 0, "operator_unavailable", datetime.now(UTC))
    )

    def drop() -> None:
        stand_db.execute("DELETE FROM shop.reconciliation_items WHERE run_id = %s", (run_id,))
        stand_db.execute("DELETE FROM shop.reconciliation_runs WHERE id = %s", (run_id,))

    cleanup.add(f"run {run_id}", drop)
    return run_id


def _top_up_row(customer: uuid.UUID, credited_via: str, run_id: uuid.UUID | None) -> tuple[Any, ...]:
    top_up_id = uuid.uuid7()
    return (top_up_id, customer, f"qa-{top_up_id}", uuid.uuid4(), credited_via, run_id)


@pytest.mark.parametrize(
    ("credited_via", "with_run"),
    [
        pytest.param("reconciliation", False, id="recovered_without_its_run"),
        pytest.param("webhook", True, id="webhook_credit_naming_a_run"),
    ],
)
def test_c12_top_up_names_its_run_exactly_when_recovered(stand_db, cleanup, case, credited_via, with_run):
    """R18: `credited_via = reconciliation` if and only if the top-up names the run that recovered it."""
    _tables_declared(stand_db)
    run_id = _own_run(stand_db, cleanup)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    of_customer = "SELECT id FROM shop.top_ups WHERE customer_id = %s"

    with a.db_diff(stand_db, of_customer, (customer,)):
        name = _refused_by(
            psycopg.errors.CheckViolation,
            stand_db,
            INSERT_TOP_UP,
            _top_up_row(customer, credited_via, run_id if with_run else None),
            table="top_ups",
        )
    assert name == "ck_top_ups_recovered_matches_credit", name


def test_c13_recovered_top_up_with_its_run_goes_in(stand_db, cleanup, case):
    """R18: the good neighbours of c12 — recovered with its run, credited by the webhook without one (the case moved
    here from test_shop_constraints c16: a recovered top-up without its run is refused since 4.2)."""
    _tables_declared(stand_db)
    run_id = _own_run(stand_db, cleanup)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    recovered = _top_up_row(customer, "reconciliation", run_id)
    by_webhook = _top_up_row(customer, "webhook", None)
    of_customer = "SELECT id, credited_via, recovered_by_run_id FROM shop.top_ups WHERE customer_id = %s"

    inserted = [
        {"id": recovered[0], "credited_via": "reconciliation", "recovered_by_run_id": run_id},
        {"id": by_webhook[0], "credited_via": "webhook", "recovered_by_run_id": None},
    ]
    with a.db_diff(stand_db, of_customer, (customer,), inserted=inserted):
        stand_db.execute(INSERT_TOP_UP, recovered)
        stand_db.execute(INSERT_TOP_UP, by_webhook)


def test_c14_one_running_run_at_most(stand_db, cleanup, request):
    """R18: the partial unique index of `running` refuses a second live run, whoever writes it."""
    _tables_declared(stand_db)
    rec.runs_served(rec.panel(request, cleanup))

    with rec.hold_mutex(stand_db, cleanup):
        name = _refused_by(
            psycopg.errors.UniqueViolation,
            stand_db,
            rec.INSERT_RUN,
            (uuid.uuid7(), datetime.now(UTC)),
            table="reconciliation_runs",
        )
    assert name == "uq_reconciliation_runs_running", name


@pytest.mark.parametrize(
    ("status", "cursor_to", "failure", "finished"),
    [
        pytest.param("succeeded", None, None, True, id="succeeded_without_its_end"),
        pytest.param("failed", None, None, True, id="failed_without_a_failure"),
        pytest.param("failed", 10, "operator_unavailable", True, id="failed_with_an_end"),
        pytest.param("abandoned", None, None, False, id="final_without_finished_at"),
        pytest.param("finished", None, None, True, id="unknown_status"),
        pytest.param("failed", None, "timeout", True, id="unknown_failure"),
    ],
)
def test_c15_run_row_is_consistent(stand_db, status, cursor_to, failure, finished):
    """R18: a `succeeded` run has its end of the feed, a `failed` one its failure and no end, a final one its moment;
    the status and the failure are of their frozen sets."""
    _tables_declared(stand_db)
    run_id = uuid.uuid7()
    row = (run_id, "manual", status, 0, cursor_to, 0, 0, failure, datetime.now(UTC) if finished else None)

    with a.db_diff(stand_db, rec.RUN_ROW, (run_id,)):
        _refused_by(psycopg.errors.CheckViolation, stand_db, INSERT_FINISHED_RUN, row, table="reconciliation_runs")


@pytest.mark.parametrize(
    ("action", "with_top_up"),
    [
        pytest.param("unknown_payment", True, id="unknown_payment_naming_a_top_up"),
        pytest.param("recovered", False, id="recovered_without_a_top_up"),
        pytest.param("refunded", True, id="unknown_action"),
    ],
)
def test_c16_item_names_a_top_up_unless_the_payment_is_unknown(stand_db, cleanup, case, action, with_top_up):
    """R18: every item but `unknown_payment` names the top-up it settled; the action is of its frozen set."""
    _tables_declared(stand_db)
    run_id = _own_run(stand_db, cleanup)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    top_up = shop.seed_top_up(stand_db, customer, "25.50", status="pending", payment_id=uuid.uuid4())
    of_run = "SELECT id FROM shop.reconciliation_items WHERE run_id = %s"
    row = (uuid.uuid7(), run_id, uuid.uuid4(), uuid.uuid4(), top_up if with_top_up else None, action)

    with a.db_diff(stand_db, of_run, (run_id,)):
        _refused_by(psycopg.errors.CheckViolation, stand_db, INSERT_ITEM, row, table="reconciliation_items")


def test_c17_run_lists_an_event_once(stand_db, cleanup, case):
    """R18: one item per event in a run; the good neighbours — `unknown_payment` without a top-up, the same event in
    another run — go in."""
    _tables_declared(stand_db)
    run_id, other_run = _own_run(stand_db, cleanup), _own_run(stand_db, cleanup)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    top_up = shop.seed_top_up(stand_db, customer, "25.50", status="pending", payment_id=uuid.uuid4())
    event_id, payment_id = uuid.uuid4(), uuid.uuid4()
    of_event = "SELECT id, run_id, action, amount FROM shop.reconciliation_items WHERE event_id = %s"

    first = (uuid.uuid7(), run_id, event_id, payment_id, None, "unknown_payment")
    again = (uuid.uuid7(), other_run, event_id, payment_id, top_up, "already_applied")
    inserted = [
        {"id": first[0], "run_id": run_id, "action": "unknown_payment", "amount": Decimal("25.50")},
        {"id": again[0], "run_id": other_run, "action": "already_applied", "amount": Decimal("25.50")},
    ]
    with a.db_diff(stand_db, of_event, (event_id,), inserted=inserted):
        stand_db.execute(INSERT_ITEM, first)
        stand_db.execute(INSERT_ITEM, again)

    with a.db_diff(stand_db, of_event, (event_id,)):
        _refused_by(
            psycopg.errors.UniqueViolation,
            stand_db,
            INSERT_ITEM,
            (uuid.uuid7(), run_id, event_id, payment_id, top_up, "already_applied"),
            table="reconciliation_items",
        )
