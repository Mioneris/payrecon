"""Rules the paymock database keeps by itself for fault rules and webhook deliveries (`database.logic_in_db:
constraints`, revision `12d3def76534`, scratchpad-paymock-webhooks § Design «Данные»): the last line behind the domain.

S3 (pass over the code): the API and the aggregates refuse first (`FaultRuleIn`, `FaultRule.create`, the delivery
status machine), so each constraint is proven by writing straight to the stand database: the bad row is refused by
name, the good neighbour goes in. NOP — breaking the constraint in the revision turns the refusal test red.

Isolation and harm if a refusal is ever missed (NOP lets the bad row in):
- a rule written here names a payment of a merchant of its own (random `merchant_id`, no events): it never matches an
  event of the stand. Rules and payments go at the end of the test;
- a delivery written here refers to the event of the test's own settled payment and is never due (no
  `next_attempt_at`, or a status the dispatcher does not take): no worker sends it. It goes at the end of the test; the
  event and its own delivery stay, like every row of the feed (D-0018).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from qa.support import paymock

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

INSERT_PAYMENT = (
    "INSERT INTO paymock.payments (id, merchant_id, merchant_reference, idempotency_key, client_secret, amount,"
    " currency, status, card_last4, failure_code, expires_at, created_at, updated_at)"
    " VALUES (%s, %s, %s, %s, 'qa-secret', '12.50', 'USD', 'requires_payment', NULL, NULL, %s, %s, %s)"
)
INSERT_RULE = (
    "INSERT INTO paymock.fault_rules (id, mode, delay_s, remaining, event_type, payment_id, created_at, updated_at)"
    " VALUES (%(id)s, %(mode)s, %(delay_s)s, %(remaining)s, %(event_type)s, %(payment_id)s, %(at)s, %(at)s)"
)
INSERT_DELIVERY = (
    "INSERT INTO paymock.webhook_deliveries (id, event_id, trigger, fault, fault_rule_id, status, attempt,"
    " response_code, last_failure, next_attempt_at, delivered_at, created_at, updated_at)"
    " VALUES (%(id)s, %(event_id)s, %(trigger)s, %(fault)s, NULL, %(status)s, %(attempt)s, %(response_code)s,"
    " %(last_failure)s, %(next_attempt_at)s, %(delivered_at)s, %(at)s, %(at)s)"
)
# Far from now: a row that slips in past a broken constraint is never due for the dispatcher.
FAR = datetime(2099, 1, 1, tzinfo=UTC)


def _refused(constraint: str, stand_db: Any, sql: str, params: dict[str, Any]) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as refused:
        stand_db.execute(sql, params)
    assert refused.value.diag.constraint_name == constraint, (
        f"expected {constraint} to refuse the row, got {refused.value.diag.constraint_name}: {refused.value}"
    )


def _own_payment(stand_db: Any, cleanup: Any) -> uuid.UUID:
    """A payment of a merchant of this test alone, never paid and never past its deadline during the test."""
    merchant_id, payment_id = uuid.uuid4(), uuid.uuid4()
    cleanup.add(
        f"rules and payments of merchant {merchant_id}",
        lambda: (
            stand_db.execute("DELETE FROM paymock.fault_rules WHERE payment_id = %s", (payment_id,)),
            stand_db.execute("DELETE FROM paymock.payments WHERE merchant_id = %s", (merchant_id,)),
        ),
    )
    stand_db.execute(
        INSERT_PAYMENT,
        (
            payment_id,
            merchant_id,
            f"QA-{uuid.uuid4().hex[:12]}",
            f"QA-{uuid.uuid4().hex}",
            datetime.now(UTC) + timedelta(minutes=30),
            NOW,
            NOW,
        ),
    )
    return payment_id


def _rule(payment_id: uuid.UUID, **columns: Any) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "mode": "drop",
        "delay_s": None,
        "remaining": None,
        "event_type": None,
        "payment_id": payment_id,
        "at": NOW,
    } | columns


def _settled_event(request: Any, cleanup: Any, case: Any, stand_db: Any) -> uuid.UUID:
    """The event of a payment of the stand's merchant, paid through the API (it stays, like every feed row)."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment(merchant, case)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    [event] = paymock.events_of(stand_db, payment["id"])
    return event["id"]


def _delivery(event_id: uuid.UUID, **columns: Any) -> dict[str, Any]:
    """A finished delivery by default: failed after five refused attempts, never due again."""
    return {
        "id": uuid.uuid4(),
        "event_id": event_id,
        "trigger": "manual",
        "fault": None,
        "status": "failed",
        "attempt": 5,
        "response_code": 503,
        "last_failure": "http_status",
        "next_attempt_at": None,
        "delivered_at": None,
        "at": NOW,
    } | columns


def _forget_deliveries(stand_db: Any, cleanup: Any, rows: list[dict[str, Any]]) -> None:
    ids = [row["id"] for row in rows]
    cleanup.add(
        "deliveries written by the test",
        lambda: stand_db.execute("DELETE FROM paymock.webhook_deliveries WHERE id = ANY(%s)", (ids,)),
    )


# ---------------------------------------------------------------- fault_rules


@pytest.mark.parametrize(
    ("columns", "constraint"),
    [
        pytest.param({"mode": "delay"}, "ck_fault_rules_delay_matches_mode", id="delay_without_delay_s"),
        pytest.param({"mode": "drop", "delay_s": 5}, "ck_fault_rules_delay_matches_mode", id="drop_with_delay_s"),
        pytest.param({"mode": "delay", "delay_s": 0}, "ck_fault_rules_delay_s_range", id="delay_s_0"),
        pytest.param({"mode": "delay", "delay_s": 3601}, "ck_fault_rules_delay_s_range", id="delay_s_3601"),
        pytest.param({"remaining": -1}, "ck_fault_rules_remaining_range", id="remaining_negative"),
        pytest.param({"remaining": 1001}, "ck_fault_rules_remaining_range", id="remaining_1001"),
        pytest.param({"mode": "explode"}, "ck_fault_rules_fault_mode", id="unknown_mode"),
        pytest.param({"event_type": "payment.refunded"}, "ck_fault_rules_event_type", id="unknown_event_type"),
    ],
)
def test_c1_rule_out_of_its_invariants_is_refused(cleanup, stand_db, columns, constraint):
    payment_id = _own_payment(stand_db, cleanup)

    _refused(constraint, stand_db, INSERT_RULE, _rule(payment_id, **columns))

    assert stand_db.all("SELECT id FROM paymock.fault_rules WHERE payment_id = %s", (payment_id,)) == []


def test_c2_rule_on_the_bounds_is_stored(cleanup, stand_db):
    payment_id = _own_payment(stand_db, cleanup)
    rows = [
        _rule(payment_id, mode="delay", delay_s=1, remaining=0),
        _rule(payment_id, mode="delay", delay_s=3600, remaining=1000),
        _rule(payment_id, mode="deliver", event_type="payment.expired"),
    ]

    for row in rows:
        assert stand_db.execute(INSERT_RULE, row) == 1

    stored = stand_db.all(
        "SELECT id, mode, delay_s, remaining FROM paymock.fault_rules WHERE payment_id = %s", (payment_id,)
    )
    assert sorted((r["mode"], r["delay_s"], r["remaining"]) for r in stored) == [
        ("delay", 1, 0),
        ("delay", 3600, 1000),
        ("deliver", None, None),
    ]


# ---------------------------------------------------------------- webhook_deliveries


@pytest.mark.parametrize(
    ("columns", "constraint"),
    [
        pytest.param({"attempt": -1}, "ck_webhook_deliveries_attempt_not_negative", id="attempt_negative"),
        pytest.param({"response_code": 99}, "ck_webhook_deliveries_response_code_range", id="response_code_99"),
        pytest.param({"response_code": 600}, "ck_webhook_deliveries_response_code_range", id="response_code_600"),
        pytest.param(
            {"status": "scheduled", "attempt": 0},
            "ck_webhook_deliveries_next_attempt_matches_status",
            id="scheduled_without_next_attempt",
        ),
        pytest.param(
            {"next_attempt_at": FAR}, "ck_webhook_deliveries_next_attempt_matches_status", id="failed_with_next_attempt"
        ),
        pytest.param(
            {"status": "delivered", "response_code": 200, "last_failure": None},
            "ck_webhook_deliveries_delivered_matches_status",
            id="delivered_without_delivered_at",
        ),
        pytest.param(
            {"delivered_at": NOW}, "ck_webhook_deliveries_delivered_matches_status", id="failed_with_delivered_at"
        ),
        pytest.param(
            {"status": "dropped", "fault": "drop", "attempt": 1},
            "ck_webhook_deliveries_dropped_never_attempted",
            id="dropped_with_an_attempt",
        ),
        pytest.param({"status": "lost"}, "ck_webhook_deliveries_delivery_status", id="unknown_status"),
        pytest.param({"trigger": "cron"}, "ck_webhook_deliveries_delivery_trigger", id="unknown_trigger"),
        pytest.param({"fault": "explode"}, "ck_webhook_deliveries_fault_mode", id="unknown_fault"),
        pytest.param({"last_failure": "dns"}, "ck_webhook_deliveries_delivery_failure", id="unknown_failure"),
    ],
)
def test_c3_delivery_out_of_its_invariants_is_refused(request, cleanup, case, stand_db, columns, constraint):  # noqa: PLR0913, PLR0917
    event_id = _settled_event(request, cleanup, case, stand_db)
    row = _delivery(event_id, **columns)
    _forget_deliveries(stand_db, cleanup, [row])

    _refused(constraint, stand_db, INSERT_DELIVERY, row)

    assert stand_db.all("SELECT id FROM paymock.webhook_deliveries WHERE id = %s", (row["id"],)) == []


def test_c4_delivery_in_each_final_status_is_stored(request, cleanup, case, stand_db):
    event_id = _settled_event(request, cleanup, case, stand_db)
    rows = [
        _delivery(event_id),
        _delivery(event_id, status="delivered", response_code=200, last_failure=None, delivered_at=NOW),
        _delivery(event_id, status="dropped", fault="drop", attempt=0, response_code=None, last_failure=None),
        _delivery(event_id, response_code=100, last_failure="http_status"),
        _delivery(event_id, response_code=599, last_failure="http_status"),
    ]
    _forget_deliveries(stand_db, cleanup, rows)

    for row in rows:
        assert stand_db.execute(INSERT_DELIVERY, row) == 1

    stored = stand_db.all(
        "SELECT status, attempt, response_code FROM paymock.webhook_deliveries WHERE id = ANY(%s)",
        ([row["id"] for row in rows],),
    )
    assert sorted((r["status"], r["attempt"], r["response_code"]) for r in stored) == [
        ("delivered", 5, 200),
        ("dropped", 0, None),
        ("failed", 5, 100),
        ("failed", 5, 503),
        ("failed", 5, 599),
    ]
