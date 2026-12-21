"""Rules the paymock database keeps by itself (`database.logic_in_db: constraints`): the last line behind the domain.

S3 (pass over the code, scratchpad-paymock-payments § Design, Data): the API cannot reach these refusals — `Money`, the
schema and `Payment` refuse first. The constraints of the revision `3a1f0c9d7b52` still guard every other writer (the
expiry timer of 3.2, a migration, a hand-made fix), so each is proven here by writing straight to the stand database:
the bad row is refused by name and nothing is left behind; the good neighbour goes in. NOP — breaking the constraint in
the revision turns the refusal test red.

Isolation. Payments written here belong to a merchant of their own (a random `merchant_id`): the API, scoped to the
stand's merchant, never sees them, and they carry no events, so deleting them shifts nothing. Events are never written
here for good: the feed is append-only (D-0018) and a parallel walker of it (test_events_feed M12) would see a stray row
as a gap or a repeat. Every event insert below is one the database must refuse.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from qa.kit import assertions as a
from qa.support import paymock

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
# expires_at ahead of the wall clock: a payment past it is expired by paymock's background reconciliation (3.2),
# which writes an event and a delivery, and the row could no longer be deleted (FK RESTRICT).

INSERT_PAYMENT = (
    "INSERT INTO paymock.payments (id, merchant_id, merchant_reference, idempotency_key, client_secret, amount,"
    " currency, status, card_last4, failure_code, expires_at, created_at, updated_at)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)
PAYMENTS_OF = (
    "SELECT id, merchant_id, idempotency_key, amount, currency, status, card_last4, failure_code"
    " FROM paymock.payments WHERE merchant_id = %s"
)
INSERT_EVENT = "INSERT INTO paymock.events (id, payment_id, type, seq, created_at) VALUES (%s, %s, %s, %s, %s)"
# A seq the sequence never hands out (it starts at 1): a refused row may not take a real position, even by mistake.
FOREIGN_SEQ = -1


def _refused(error: type[psycopg.Error], constraint: str, stand_db: Any, sql: str, params: tuple[Any, ...]) -> None:
    with pytest.raises(error) as refused:
        stand_db.execute(sql, params)
    assert refused.value.diag.constraint_name == constraint, (
        f"expected {constraint} to refuse the row, got {refused.value.diag.constraint_name}: {refused.value}"
    )


def _payment_params(  # noqa: PLR0913 - one column of the row each, all keyword-only
    *,
    merchant_id: uuid.UUID,
    payment_id: uuid.UUID | None = None,
    idempotency_key: str | None = None,
    amount: str = "12.50",
    currency: str = "USD",
    status: str = "requires_payment",
    card_last4: str | None = None,
    failure_code: str | None = None,
) -> tuple[Any, ...]:
    return (
        payment_id or uuid.uuid4(),
        merchant_id,
        f"QA-{uuid.uuid4().hex[:12]}",
        idempotency_key or f"QA-{uuid.uuid4().hex}",
        "qa-secret",
        amount,
        currency,
        status,
        card_last4,
        failure_code,
        datetime.now(UTC) + timedelta(minutes=30),
        NOW,
        NOW,
    )


def _merchant(stand_db: Any, cleanup: Any) -> uuid.UUID:
    """A merchant of this test alone; its payments go when the test ends (they never get events)."""
    merchant_id = uuid.uuid4()
    cleanup.add(
        f"payments of merchant {merchant_id}",
        lambda: stand_db.execute("DELETE FROM paymock.payments WHERE merchant_id = %s", (merchant_id,)),
    )
    return merchant_id


def _settled_payment(request: Any, cleanup: Any, case: Any) -> uuid.UUID:
    """A payment of the stand's merchant, paid through the API: it has its one event (rows stay, like every such)."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment(merchant, case)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    return uuid.UUID(payment["id"])


# ---------------------------------------------------------------- payments


@pytest.mark.parametrize(
    ("columns", "constraint"),
    [
        pytest.param({"amount": "0.00"}, "ck_payments_amount_positive", id="zero_amount"),
        pytest.param({"amount": "-12.50"}, "ck_payments_amount_positive", id="negative_amount"),
        pytest.param({"currency": "EUR"}, "ck_payments_currency_usd", id="currency_not_usd"),
        # Two guards: no branch of card_matches_status admits an unknown status, and PostgreSQL tests checks in name
        # order, so it answers before ck_payments_payment_status. NOP breaks both.
        pytest.param({"status": "refunded"}, "ck_payments_card_matches_status", id="unknown_status"),
        pytest.param(
            {"status": "failed", "card_last4": "0002", "failure_code": "stolen_card"},
            "ck_payments_failure_code",
            id="unknown_failure_code",
        ),
        pytest.param({"status": "succeeded"}, "ck_payments_card_matches_status", id="succeeded_without_card"),
        pytest.param(
            {"status": "succeeded", "card_last4": "4242", "failure_code": "card_declined"},
            "ck_payments_card_matches_status",
            id="succeeded_with_failure",
        ),
        pytest.param(
            {"status": "failed", "card_last4": "0002"}, "ck_payments_card_matches_status", id="failed_without_code"
        ),
        pytest.param(
            {"status": "failed", "failure_code": "card_declined"},
            "ck_payments_card_matches_status",
            id="failed_without_card",
        ),
        pytest.param(
            {"status": "requires_payment", "card_last4": "4242"},
            "ck_payments_card_matches_status",
            id="unpaid_with_card",
        ),
        pytest.param(
            {"status": "expired", "failure_code": "card_declined"},
            "ck_payments_card_matches_status",
            id="expired_with_failure",
        ),
    ],
)
def test_c1_payment_row_is_consistent(stand_db, cleanup, columns, constraint):
    merchant_id = _merchant(stand_db, cleanup)

    with a.db_diff(stand_db, PAYMENTS_OF, (merchant_id,)):
        _refused(
            psycopg.errors.CheckViolation,
            constraint,
            stand_db,
            INSERT_PAYMENT,
            _payment_params(merchant_id=merchant_id, **columns),
        )


@pytest.mark.parametrize(
    "columns",
    [
        pytest.param({"status": "requires_payment"}, id="requires_payment"),
        pytest.param({"status": "succeeded", "card_last4": "4242"}, id="succeeded"),
        pytest.param({"status": "failed", "card_last4": "0002", "failure_code": "card_declined"}, id="failed"),
        pytest.param({"status": "failed", "card_last4": "9995", "failure_code": "insufficient_funds"}, id="failed_nsf"),
        pytest.param({"status": "expired"}, id="expired"),
    ],
)
def test_c2_consistent_payment_rows_go_in(stand_db, cleanup, columns):
    """The good neighbours of c1: every status with its own card columns, and the smallest amount."""
    merchant_id = _merchant(stand_db, cleanup)
    payment_id = uuid.uuid4()
    params = _payment_params(merchant_id=merchant_id, payment_id=payment_id, amount="0.01", **columns)

    inserted = [
        {
            "id": payment_id,
            "merchant_id": merchant_id,
            "idempotency_key": a.ANY,
            "amount": a.ANY,
            "currency": "USD",
            "status": columns["status"],
            "card_last4": columns.get("card_last4"),
            "failure_code": columns.get("failure_code"),
        }
    ]
    with a.db_diff(stand_db, PAYMENTS_OF, (merchant_id,), inserted=inserted):
        stand_db.execute(INSERT_PAYMENT, params)


def test_c3_a_key_makes_one_payment_per_merchant(stand_db, cleanup):
    """uq_payments_merchant_id_idempotency_key — what ON CONFLICT of the create stands on; another merchant's twin key
    is its own."""
    merchant_id = _merchant(stand_db, cleanup)
    key = f"QA-{uuid.uuid4().hex}"
    stand_db.execute(INSERT_PAYMENT, _payment_params(merchant_id=merchant_id, idempotency_key=key))

    with a.db_diff(stand_db, PAYMENTS_OF, (merchant_id,)):
        _refused(
            psycopg.errors.UniqueViolation,
            "uq_payments_merchant_id_idempotency_key",
            stand_db,
            INSERT_PAYMENT,
            _payment_params(merchant_id=merchant_id, idempotency_key=key, amount="99.00"),
        )

    other = _merchant(stand_db, cleanup)
    inserted = [
        {
            "id": a.ANY,
            "merchant_id": other,
            "idempotency_key": key,
            "amount": a.ANY,
            "currency": "USD",
            "status": "requires_payment",
            "card_last4": None,
            "failure_code": None,
        }
    ]
    with a.db_diff(stand_db, PAYMENTS_OF, (other,), inserted=inserted):
        stand_db.execute(INSERT_PAYMENT, _payment_params(merchant_id=other, idempotency_key=key))


# ---------------------------------------------------------------- events


def test_c4_event_type_is_one_of_the_payment_facts(request, stand_db, cleanup, case):
    payment_id = _settled_payment(request, cleanup, case)

    with a.db_diff(stand_db, paymock.EVENTS_OF, (payment_id,)):
        _refused(
            psycopg.errors.CheckViolation,
            "ck_events_event_type",
            stand_db,
            INSERT_EVENT,
            (uuid.uuid4(), payment_id, "payment.refunded", FOREIGN_SEQ, NOW),
        )


def test_c5_a_feed_position_is_taken_once(request, stand_db, cleanup, case):
    """uq_events_seq: the feed's order and its index — two events never share a position."""
    payment_id = _settled_payment(request, cleanup, case)
    taken = stand_db.scalar("SELECT seq FROM paymock.events WHERE payment_id = %s", (payment_id,))

    with a.db_diff(stand_db, paymock.EVENTS_OF, (payment_id,)):
        _refused(
            psycopg.errors.UniqueViolation,
            "uq_events_seq",
            stand_db,
            INSERT_EVENT,
            (uuid.uuid4(), payment_id, "payment.succeeded", taken, NOW),
        )


def test_c6_event_names_a_stored_payment(stand_db):
    missing = uuid.uuid4()

    with a.db_diff(stand_db, paymock.EVENTS_OF, (missing,)):
        _refused(
            psycopg.errors.ForeignKeyViolation,
            "fk_events_payment_id_payments",
            stand_db,
            INSERT_EVENT,
            (uuid.uuid4(), missing, "payment.succeeded", FOREIGN_SEQ, NOW),
        )


def test_c7_payment_with_an_event_cannot_be_deleted(request, stand_db, cleanup, case):
    """FK ON DELETE RESTRICT (RestrictViolation, not the deferrable NO ACTION): an event keeps its payment."""
    payment_id = _settled_payment(request, cleanup, case)

    with a.db_diff(stand_db, paymock.PAYMENT_ROW, (payment_id,)):
        _refused(
            psycopg.errors.RestrictViolation,
            "fk_events_payment_id_payments",
            stand_db,
            "DELETE FROM paymock.payments WHERE id = %s",
            (payment_id,),
        )
