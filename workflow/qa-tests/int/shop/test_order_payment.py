"""Paying an order from the balance (R1-R6 of scratchpad-ledger-order-payment § Design; S1: written before the code).

Every payer is a customer of the test's own with an account seeded by `shop.own_account` (a `topup_credit` entry
of the same amount: I1 holds from the first row). Each test first asserts `shop.no_account_yet` — on a stand without
the feature it fails there, on behaviour, before any ledger row is seeded.

R4 and R5 need two transactions on one account row for sure: the test holds the row itself (a gate — its own
connection, `FOR NO KEY UPDATE`) and lets the service's transactions queue behind it. Without the gate the two
requests almost always run one after the other on the stand, and a payment without the account lock would pass.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB, stand_dsn
from qa.kit.http import Api
from qa.support import shop

PRICE = Decimal("80.00")  # HEADPHONES-80, the product of every payment here
SERVICE_APP = "shop-api"  # application_name of the service's connections (bootstrap/container.py:25)
LOCK_ROW = "SELECT 1 FROM shop.accounts WHERE id = %s FOR NO KEY UPDATE"


def _payer(api: Api, stand_db: StandDB, cleanup: Any, case: Any, balance: str) -> tuple[uuid.UUID, Api, uuid.UUID]:
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)
    shop.no_account_yet(client)
    return customer, client, shop.own_account(stand_db, cleanup, customer, balance)


def _order(client: Api) -> uuid.UUID:
    return uuid.UUID(shop.place_order(client, shop.HEADPHONES)["id"])


@contextmanager
def _nothing_written(stand_db: StandDB, account_id: uuid.UUID, *order_ids: uuid.UUID) -> Iterator[None]:
    """The account row, its ledger and the orders are exactly as before the call."""
    with ExitStack() as stack:
        stack.enter_context(a.db_diff(stand_db, shop.ACCOUNT_ROW, (account_id,)))
        stack.enter_context(a.db_diff(stand_db, shop.LEDGER_OF, (account_id,)))
        for order_id in order_ids:
            stack.enter_context(a.db_diff(stand_db, shop.ORDER_ROW, (order_id,)))
        yield


def _ledger_sum(stand_db: StandDB, account_id: uuid.UUID) -> Decimal:
    return stand_db.scalar(
        "SELECT coalesce(sum(amount), 0) FROM shop.ledger_entries WHERE account_id = %s", (account_id,)
    )


def _balance(stand_db: StandDB, account_id: uuid.UUID) -> Decimal:
    return stand_db.scalar("SELECT balance FROM shop.accounts WHERE id = %s", (account_id,))


# ---------------------------------------------------------------- R1: the payment


@pytest.mark.parametrize(
    ("balance", "after"),
    [pytest.param("100.00", "20.00", id="enough"), pytest.param("80.00", "0.00", id="exactly_the_amount")],
)
def test_c1_pay_writes_one_debit_lowers_the_balance_and_marks_paid(api, stand_db, cleanup, case, balance, after):  # noqa: PLR0913, PLR0917
    """R1: in one go — one order_debit entry (signed amount, balance after), the balance lowered, the order paid."""
    _, client, account = _payer(api, stand_db, cleanup, case, balance)
    order_id = _order(client)

    with (
        a.db_diff(
            stand_db,
            shop.LEDGER_OF,
            (account,),
            inserted=[
                {
                    "id": a.ANY,
                    "account_id": account,
                    "kind": "order_debit",
                    "amount": -PRICE,
                    "balance_after": Decimal(after),
                    "order_id": order_id,
                    "top_up_id": None,
                    "created_at": a.ANY,
                }
            ],
        ),
        a.db_diff(stand_db, shop.ACCOUNT_ROW, (account,), changed={account: {"balance": Decimal(after)}}),
        a.db_diff(stand_db, shop.ORDER_ROW, (order_id,), changed={order_id: {"status": "paid", "paid_at": a.ANY}}),
    ):
        paid = a.status(client.post(shop.pay_path(order_id)), 200)

    assert set(paid) == shop.ORDER_FIELDS, f"OrderOut fields: {paid!r}"
    assert paid["id"] == str(order_id)
    assert paid["status"] == "paid"
    assert paid["amount"] == f"{PRICE:.2f}"
    paid_at = datetime.fromisoformat(a.field(paid, "paid_at"))
    assert paid_at.tzinfo is not None, f"paid_at without a zone: {paid['paid_at']!r}"
    assert abs(datetime.now(UTC) - paid_at) < timedelta(minutes=5)
    stored = stand_db.one("SELECT paid_at FROM shop.orders WHERE id = %s", (order_id,))
    assert abs(stored["paid_at"] - paid_at) < timedelta(seconds=1), f"paid_at {paid_at} vs stored {stored}"

    # I1: the balance is the sum of the account's entries.
    a.money(_ledger_sum(stand_db, account), after)
    # The owner reads the paid order the same way it was answered.
    assert a.status(client.get(f"{shop.ORDERS}/{order_id}"), 200) == paid


# ---------------------------------------------------------------- R2: paying again


def test_c2_paying_a_paid_order_again_answers_the_same_and_writes_nothing(api, stand_db, cleanup, case):
    """R2 (I3): the second payment is a no-op 200 with the first answer — even though the balance is now zero, so a
    repeat that reached the balance check would read as insufficient_funds."""
    _, client, account = _payer(api, stand_db, cleanup, case, "80.00")
    order_id = _order(client)
    first = a.status(client.post(shop.pay_path(order_id)), 200)

    with _nothing_written(stand_db, account, order_id):
        again = a.status(client.post(shop.pay_path(order_id)), 200)

    assert again == first
    a.money(_balance(stand_db, account), "0.00")


# ---------------------------------------------------------------- R3: not enough money


@pytest.mark.parametrize("balance", [pytest.param("79.99", id="a_cent_short"), pytest.param("0.00", id="empty")])
def test_c3_short_balance_is_insufficient_funds_and_nothing_written(api, stand_db, cleanup, case, balance):
    """R3 (I3): refused with the order, its amount and the balance in `extra`; no entry, balance and order as were."""
    _, client, account = _payer(api, stand_db, cleanup, case, balance)
    order_id = _order(client)

    with _nothing_written(stand_db, account, order_id):
        body = a.error(client.post(shop.pay_path(order_id)), "business", code="insufficient_funds")

    assert a.field(body, "extra") == {"order_id": str(order_id), "amount": f"{PRICE:.2f}", "balance": balance}
    assert a.status(client.get(f"{shop.ORDERS}/{order_id}"), 200)["status"] == "unpaid"


# ---------------------------------------------------------------- R4: two payments at once (R7 of the brief)


def _behind(stand_db: StandDB, gate_pid: int) -> set[int]:
    """Backends of the service waiting on a lock whose chain of blockers reaches the gate."""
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


def _await_queue(stand_db: StandDB, gate_pid: int, *, size: int) -> None:
    """Both payments are queued behind the gate. The gate must open before the first waiter's lock_timeout (2 s):
    the second waiter gets 1.2 s after the first one appears."""
    first_seen: float | None = None
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        waiting = _behind(stand_db, gate_pid)
        if len(waiting) >= size:
            return
        if waiting and first_seen is None:
            first_seen = time.monotonic()
        if first_seen is not None and time.monotonic() - first_seen > 1.2:
            break
        time.sleep(0.02)
    msg = f"the payments did not queue behind the gate (pid {gate_pid}): waiting={_behind(stand_db, gate_pid)}"
    raise AssertionError(msg)


@pytest.mark.timing
def test_c4_two_payments_at_once_one_is_paid_the_other_is_short(api, stand_db, cleanup, case):
    """R4: $100, two orders of $80 paid at once — exactly one 200 paid and one 422 insufficient_funds; one order
    paid, the balance 20.00, two entries (+100, -80) summing to it (I1). A lost update gives two 200 and SUM -60."""
    _, client, account = _payer(api, stand_db, cleanup, case, "100.00")
    order_ids = [_order(client), _order(client)]

    gate = psycopg.connect(stand_dsn())
    cleanup.add("the gate connection", gate.close)
    gate.execute(LOCK_ROW, (account,))
    payers = [client.with_headers() for _ in order_ids]  # one httpx client per thread
    for payer in payers:
        cleanup.add("a payer client", payer.close)

    with ThreadPoolExecutor(max_workers=len(order_ids)) as pool:
        futures = [
            pool.submit(payer.post, shop.pay_path(order_id)) for payer, order_id in zip(payers, order_ids, strict=True)
        ]
        try:
            _await_queue(stand_db, gate.info.backend_pid, size=len(order_ids))
        finally:
            gate.commit()
        responses = dict(zip(order_ids, (future.result(timeout=30) for future in futures), strict=True))

    by_status = sorted(responses.items(), key=lambda item: item[1].status_code)
    assert [r.status_code for _, r in by_status] == [200, 422], {
        str(o): (r.status_code, r.text) for o, r in responses.items()
    }
    (paid_id, paid_response), (short_id, short_response) = by_status
    assert a.status(paid_response, 200)["status"] == "paid"
    short = a.error(short_response, "business", code="insufficient_funds")
    assert a.field(short, "extra") == {"order_id": str(short_id), "amount": "80.00", "balance": "20.00"}

    statuses = {
        row["id"]: row["status"]
        for row in stand_db.all("SELECT id, status FROM shop.orders WHERE id = ANY(%s)", (order_ids,))
    }
    assert statuses == {paid_id: "paid", short_id: "unpaid"}
    a.money(_balance(stand_db, account), "20.00")
    entries = stand_db.all(
        "SELECT kind, amount, order_id FROM shop.ledger_entries WHERE account_id = %s ORDER BY id", (account,)
    )
    assert [(e["kind"], e["amount"], e["order_id"]) for e in entries] == [
        ("topup_credit", Decimal("100.00"), None),
        ("order_debit", Decimal("-80.00"), paid_id),
    ], entries
    a.money(_ledger_sum(stand_db, account), "20.00")


# ---------------------------------------------------------------- R5: the account is held too long


@pytest.mark.timing
def test_c5_account_held_past_lock_timeout_is_busy_then_the_same_request_pays(api, stand_db, cleanup, case):
    """R5: the account row held by another transaction past lock_timeout (2 s) — 503 busy with Retry-After, nothing
    written; once released, the same request pays."""
    _, client, account = _payer(api, stand_db, cleanup, case, "100.00")
    order_id = _order(client)

    gate = psycopg.connect(stand_dsn())
    cleanup.add("the gate connection", gate.close)
    gate.execute(LOCK_ROW, (account,))
    try:
        with _nothing_written(stand_db, account, order_id):
            started = time.monotonic()
            response = client.post(shop.pay_path(order_id))
            waited = time.monotonic() - started
    finally:
        gate.rollback()

    a.error(response, "busy", code="busy")
    assert response.headers.get("Retry-After") == "1", f"Retry-After: {response.headers.get('Retry-After')!r}"
    assert waited >= 1.5, f"answered busy after {waited:.2f} s: it did not wait for the lock"

    assert a.status(client.post(shop.pay_path(order_id)), 200)["status"] == "paid"
    a.money(_balance(stand_db, account), "20.00")


# ---------------------------------------------------------------- R6: the owner and the entry


def test_c6_foreign_order_reads_as_absent_and_nothing_written(api, stand_db, cleanup, case):
    """R6: paying someone else's order answers like a missing one; neither the payer's money nor the order moves."""
    _, payer, account = _payer(api, stand_db, cleanup, case, "100.00")
    owner = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    owner_client = shop.as_customer(api, owner)
    foreign_id = _order(owner_client)

    with _nothing_written(stand_db, account, foreign_id):
        foreign = a.error(payer.post(shop.pay_path(foreign_id)), "not_found", code="order_not_found")
    assert a.field(foreign, "extra.order_id") == str(foreign_id)

    missing_id = uuid.uuid4()
    with _nothing_written(stand_db, account):
        missing = a.error(payer.post(shop.pay_path(missing_id)), "not_found", code="order_not_found")
    assert a.field(missing, "extra.order_id") == str(missing_id)
    assert set(foreign) == set(missing)
    assert foreign["message"] == missing["message"]

    assert a.status(owner_client.get(f"{shop.ORDERS}/{foreign_id}"), 200)["status"] == "unpaid"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        pytest.param("POST", shop.pay_path(uuid.UUID(int=0)), id="pay"),
        pytest.param("GET", shop.ACCOUNT, id="account"),
        pytest.param("GET", shop.LEDGER, id="ledger"),
    ],
)
def test_c7_no_token_is_token_missing(api, method, path):
    """R6: the money entries are the customer's own — without a token there is nothing to answer."""
    a.error(api.anonymous().request(method, path), "unauthorized", code="token_missing")


def test_c8_customer_without_account_cannot_pay(api, stand_db, cleanup, case):
    """R6: no account — account_not_found naming the customer; the order stays unpaid, no account appears."""
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    client = shop.as_customer(api, customer)
    order_id = _order(client)

    with (
        a.db_diff(stand_db, shop.ORDER_ROW, (order_id,)),
        a.db_diff(stand_db, "SELECT id FROM shop.accounts WHERE customer_id = %s", (customer,)),
    ):
        body = a.error(client.post(shop.pay_path(order_id)), "not_found", code="account_not_found")
    assert a.field(body, "extra.customer_id") == str(customer)
