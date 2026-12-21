"""Rules the shop database keeps by itself (`database.logic_in_db: constraints`): the last line behind the domain.

S3 (pass over the code): the API cannot reach these refusals — the catalog and the accounts are a seed, the domain
refuses first (`Money`, `Product`, `Order.place`). The constraints still guard every other writer (a migration, a
later use case, a hand-made fix), so each is proven here by writing straight to the stand database: the bad row is
refused by name and nothing is left behind; the good neighbour row goes in. NOP — breaking the constraint in the
revision `71deeab265b0` turns the refusal test red.

`ledger_entries` (c8-c14, R9 of scratchpad-ledger-order-payment § Design, S3): the same, for the revision
`61ddd1055652` — the signed amount and its one reference by kind, the non-negative balance after, one entry per order
and per top-up, entries keep their account and order (RESTRICT), and `accounts` at `fillfactor = 70`.

`top_ups`, `webhook_events` and the foreign key of the ledger's `top_up_id` (c15-c22, R22 of
scratchpad-top-up-webhook § Design «Данные», S1: written before the code): each test first asserts that the
constraint it proves is declared — on a stand without the revision it fails there, on an assertion, before a row is
written. Since 4.1 a credit references a real top-up (c9, c11, c12 seed one through `shop.seed_top_up`); a CHECK refuses
before the foreign key is looked at, so c8 keeps a random top-up id.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from qa.kit import assertions as a
from qa.support import shop

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

INSERT_ACCOUNT = "INSERT INTO shop.accounts (id, customer_id, currency, balance) VALUES (%s, %s, %s, %s)"
INSERT_PRODUCT = "INSERT INTO shop.products (id, sku, title, price) VALUES (%s, %s, %s, %s)"
INSERT_ORDER = (
    "INSERT INTO shop.orders (id, customer_id, product_id, amount, status, created_at, paid_at)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s)"
)
ACCOUNTS_OF = "SELECT id, currency, balance FROM shop.accounts WHERE customer_id = %s"
PRODUCT_BY_SKU = "SELECT id, price FROM shop.products WHERE sku = %s"
INSERT_ENTRY = (
    "INSERT INTO shop.ledger_entries (id, account_id, kind, amount, balance_after, order_id, top_up_id, created_at)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
)
INSERT_TOP_UP = (
    "INSERT INTO shop.top_ups (id, customer_id, idempotency_key, amount, status, operator_payment_id, credited_via,"
    " credited_at, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)
INSERT_WEBHOOK_EVENT = (
    "INSERT INTO shop.webhook_events (id, event_id, payment_id, type, signature_ok, outcome, received_at)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s)"
)


def _refused(error: type[psycopg.Error], constraint: str, stand_db: Any, sql: str, params: tuple[Any, ...]) -> None:
    with pytest.raises(error) as refused:
        stand_db.execute(sql, params)
    assert refused.value.diag.constraint_name == constraint, (
        f"expected {constraint} to refuse the row, got {refused.value.diag.constraint_name}: {refused.value}"
    )


def _sku() -> str:
    return f"QA-{uuid.uuid4().hex[:12].upper()}"


def _own_product(stand_db: Any, cleanup: Any, price: str = "10.00") -> uuid.UUID:
    """Register before `own_customer`: cleanup is LIFO, and the customer's orders must go before their product."""
    product_id = uuid.uuid4()
    stand_db.execute(INSERT_PRODUCT, (product_id, _sku(), "QA product", price))
    cleanup.add(
        f"product {product_id}", lambda: stand_db.execute("DELETE FROM shop.products WHERE id = %s", (product_id,))
    )
    return product_id


def _own_account(stand_db: Any, cleanup: Any, customer_id: uuid.UUID) -> None:
    account_id = uuid.uuid4()
    stand_db.execute(INSERT_ACCOUNT, (account_id, customer_id, "USD", "0.00"))
    cleanup.add(
        f"account {account_id}", lambda: stand_db.execute("DELETE FROM shop.accounts WHERE id = %s", (account_id,))
    )


# ---------------------------------------------------------------- accounts


@pytest.mark.parametrize(
    ("currency", "balance", "constraint"),
    [
        pytest.param("EUR", "0.00", "ck_accounts_currency_usd", id="currency_not_usd"),
        pytest.param("USD", "-0.01", "ck_accounts_balance_not_negative", id="negative_balance"),
    ],
)
def test_c1_account_keeps_usd_and_non_negative_balance(stand_db, cleanup, case, currency, balance, constraint):  # noqa: PLR0913, PLR0917
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))

    with a.db_diff(stand_db, ACCOUNTS_OF, (customer,)):
        _refused(
            psycopg.errors.CheckViolation,
            constraint,
            stand_db,
            INSERT_ACCOUNT,
            (uuid.uuid4(), customer, currency, balance),
        )

    _own_account(stand_db, cleanup, customer)  # the good neighbour: USD, zero balance
    assert stand_db.all(ACCOUNTS_OF, (customer,))[0]["currency"] == "USD"


def test_c2_one_account_per_customer(stand_db, cleanup, case):
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    _own_account(stand_db, cleanup, customer)

    with a.db_diff(stand_db, ACCOUNTS_OF, (customer,)):
        _refused(
            psycopg.errors.UniqueViolation,
            "uq_accounts_customer_id",
            stand_db,
            INSERT_ACCOUNT,
            (uuid.uuid4(), customer, "USD", "0.00"),
        )


# ---------------------------------------------------------------- products


@pytest.mark.parametrize("price", ["0.00", "-1.00"], ids=["zero", "negative"])
def test_c3_product_price_is_positive(stand_db, price):
    sku = _sku()
    with a.db_diff(stand_db, PRODUCT_BY_SKU, (sku,)):
        _refused(
            psycopg.errors.CheckViolation,
            "ck_products_price_positive",
            stand_db,
            INSERT_PRODUCT,
            (uuid.uuid4(), sku, "QA product", price),
        )


def test_c4_product_sku_is_unique(stand_db, cleanup):
    product_id = _own_product(stand_db, cleanup, price="0.01")  # the good neighbour: the smallest price goes in
    sku = stand_db.scalar("SELECT sku FROM shop.products WHERE id = %s", (product_id,))

    with a.db_diff(stand_db, PRODUCT_BY_SKU, (sku,)):
        _refused(
            psycopg.errors.UniqueViolation,
            "uq_products_sku",
            stand_db,
            INSERT_PRODUCT,
            (uuid.uuid4(), sku, "QA twin", "1.00"),
        )


# ---------------------------------------------------------------- orders


@pytest.mark.parametrize(
    ("amount", "status", "paid_at", "constraint"),
    [
        pytest.param("0.00", "unpaid", None, "ck_orders_amount_positive", id="zero_amount"),
        pytest.param("-15.00", "unpaid", None, "ck_orders_amount_positive", id="negative_amount"),
        pytest.param("15.00", "refunded", None, "ck_orders_order_status", id="unknown_status"),
        pytest.param("15.00", "paid", None, "ck_orders_paid_at_matches_status", id="paid_without_paid_at"),
        pytest.param("15.00", "unpaid", NOW, "ck_orders_paid_at_matches_status", id="unpaid_with_paid_at"),
    ],
)
def test_c5_order_row_is_consistent(stand_db, cleanup, case, amount, status, paid_at, constraint):  # noqa: PLR0913, PLR0917
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))

    with a.db_diff(stand_db, shop.ORDERS_OF, (customer,)):
        _refused(
            psycopg.errors.CheckViolation,
            constraint,
            stand_db,
            INSERT_ORDER,
            (uuid.uuid4(), customer, shop.MUG, amount, status, NOW, paid_at),
        )


@pytest.mark.parametrize(
    ("status", "paid_at"),
    [pytest.param("unpaid", None, id="unpaid"), pytest.param("paid", NOW, id="paid")],
)
def test_c6_consistent_order_rows_go_in(stand_db, cleanup, case, status, paid_at):
    """The good neighbours of c5: both statuses of the frozen set, each with its own paid_at."""
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    order_id = uuid.uuid4()

    inserted = [{"id": order_id, "amount": a.ANY, "status": status, "paid_at": paid_at}]
    with a.db_diff(stand_db, shop.ORDERS_OF, (customer,), inserted=inserted):
        stand_db.execute(INSERT_ORDER, (order_id, customer, shop.MUG, "0.01", status, NOW, paid_at))


def test_c7_product_with_orders_cannot_be_deleted(stand_db, cleanup, case):
    """FK ON DELETE RESTRICT (RestrictViolation, not the deferrable NO ACTION): an order keeps its product."""
    product_id = _own_product(stand_db, cleanup)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    stand_db.execute(INSERT_ORDER, (uuid.uuid4(), customer, product_id, "10.00", "unpaid", NOW, None))

    with a.db_diff(stand_db, "SELECT id, price FROM shop.products WHERE id = %s", (product_id,)):
        _refused(
            psycopg.errors.RestrictViolation,
            "fk_orders_product_id_products",
            stand_db,
            "DELETE FROM shop.products WHERE id = %s",
            (product_id,),
        )


# ---------------------------------------------------------------- ledger entries

DEBIT = "order_debit"
CREDIT = "topup_credit"


def _declared(stand_db: Any, constraint: str) -> None:
    """The first assertion of a 4.1 constraint test: the revision declared the constraint in the shop schema."""
    names = stand_db.all(
        "SELECT c.conname FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace"
        " WHERE n.nspname = 'shop' AND c.conname = %s",
        (constraint,),
    )
    assert names == [{"conname": constraint}], f"constraint {constraint} is not declared in schema shop: {names!r}"


def _credited_top_up(stand_db: Any, customer: uuid.UUID) -> uuid.UUID:
    """A succeeded top-up of the customer for a credit to reference (FK since 4.1); it goes with the customer."""
    return shop.seed_top_up(stand_db, customer, "10.00", status="succeeded", payment_id=uuid.uuid4())


def _ledger_owner(stand_db: Any, cleanup: Any, case: Any) -> tuple[uuid.UUID, uuid.UUID]:
    """An empty account (no entries) and an order of its customer for debits to reference.

    `own_account` registers after `own_customer`: its cleanup (entries, then the account) runs first, before the
    customer's orders go.
    """
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    account_id = shop.own_account(stand_db, cleanup, customer, "0.00")
    order_id = uuid.uuid4()
    stand_db.execute(INSERT_ORDER, (order_id, customer, shop.MUG, "15.00", "paid", NOW, NOW))
    return account_id, order_id


def _entry(  # noqa: PLR0913, PLR0917
    account_id: uuid.UUID,
    kind: str,
    amount: str,
    balance_after: str,
    order_id: uuid.UUID | None,
    top_up_id: uuid.UUID | None,
) -> tuple[Any, ...]:
    return (uuid.uuid4(), account_id, kind, amount, balance_after, order_id, top_up_id, NOW)


# Each bad row breaks exactly one rule. CHECKs fire in name order (PostgreSQL >= 9.5), which is why an unknown kind is
# refused by `amount_sign` before `ledger_entry_kind`: the sign rule admits only the two known kinds.
@pytest.mark.parametrize(
    ("kind", "amount", "balance_after", "refs", "constraint"),
    [
        pytest.param(CREDIT, "10.00", "10.00", "none", "ck_ledger_entries_one_reference", id="no_reference"),
        pytest.param(
            CREDIT, "10.00", "10.00", "order", "ck_ledger_entries_reference_matches_kind", id="credit_of_order"
        ),
        pytest.param(
            DEBIT, "-10.00", "0.00", "top_up", "ck_ledger_entries_reference_matches_kind", id="debit_of_top_up"
        ),
        pytest.param(DEBIT, "10.00", "10.00", "order", "ck_ledger_entries_amount_sign", id="positive_debit"),
        pytest.param(CREDIT, "-10.00", "0.00", "top_up", "ck_ledger_entries_amount_sign", id="negative_credit"),
        pytest.param(CREDIT, "0.00", "0.00", "top_up", "ck_ledger_entries_amount_sign", id="zero_credit"),
        pytest.param("refund", "10.00", "10.00", "top_up", "ck_ledger_entries_amount_sign", id="unknown_kind"),
        pytest.param(
            CREDIT, "10.00", "-0.01", "top_up", "ck_ledger_entries_balance_after_not_negative", id="negative_after"
        ),
    ],
)
def test_c8_ledger_entry_row_is_consistent(stand_db, cleanup, case, kind, amount, balance_after, refs, constraint):  # noqa: PLR0913, PLR0917
    account_id, order_id = _ledger_owner(stand_db, cleanup, case)
    order_ref = order_id if refs == "order" else None
    top_up_ref = uuid.uuid4() if refs == "top_up" else None

    with a.db_diff(stand_db, shop.LEDGER_OF, (account_id,)):
        _refused(
            psycopg.errors.CheckViolation,
            constraint,
            stand_db,
            INSERT_ENTRY,
            _entry(account_id, kind, amount, balance_after, order_ref, top_up_ref),
        )


def _customer_of(stand_db: Any, account_id: uuid.UUID) -> uuid.UUID:
    return stand_db.scalar("SELECT customer_id FROM shop.accounts WHERE id = %s", (account_id,))


def test_c9_consistent_ledger_entries_go_in(stand_db, cleanup, case):
    """The good neighbours of c8: a credit of a top-up and a debit of an order, each down to zero balance after."""
    account_id, order_id = _ledger_owner(stand_db, cleanup, case)
    credit = _entry(
        account_id, CREDIT, "0.01", "0.01", None, _credited_top_up(stand_db, _customer_of(stand_db, account_id))
    )
    debit = _entry(account_id, DEBIT, "-0.01", "0.00", order_id, None)

    inserted = [
        {"id": credit[0], "kind": CREDIT, "amount": Decimal("0.01"), "order_id": None, "top_up_id": credit[6]},
        {"id": debit[0], "kind": DEBIT, "amount": Decimal("-0.01"), "order_id": order_id, "top_up_id": None},
    ]
    with a.db_diff(stand_db, shop.LEDGER_OF, (account_id,), inserted=inserted):
        stand_db.execute(INSERT_ENTRY, credit)
        stand_db.execute(INSERT_ENTRY, debit)


def test_c10_an_order_is_debited_once(stand_db, cleanup, case):
    account_id, order_id = _ledger_owner(stand_db, cleanup, case)
    stand_db.execute(INSERT_ENTRY, _entry(account_id, DEBIT, "-15.00", "0.00", order_id, None))

    with a.db_diff(stand_db, shop.LEDGER_OF, (account_id,)):
        _refused(
            psycopg.errors.UniqueViolation,
            "uq_ledger_entries_order_id",
            stand_db,
            INSERT_ENTRY,
            _entry(account_id, DEBIT, "-15.00", "0.00", order_id, None),
        )


def test_c11_a_top_up_is_credited_once(stand_db, cleanup, case):
    account_id, _ = _ledger_owner(stand_db, cleanup, case)
    top_up_id = _credited_top_up(stand_db, _customer_of(stand_db, account_id))
    stand_db.execute(INSERT_ENTRY, _entry(account_id, CREDIT, "10.00", "10.00", None, top_up_id))

    with a.db_diff(stand_db, shop.LEDGER_OF, (account_id,)):
        _refused(
            psycopg.errors.UniqueViolation,
            "uq_ledger_entries_top_up_id",
            stand_db,
            INSERT_ENTRY,
            _entry(account_id, CREDIT, "10.00", "20.00", None, top_up_id),
        )


def test_c12_account_with_entries_cannot_be_deleted(stand_db, cleanup, case):
    account_id, _ = _ledger_owner(stand_db, cleanup, case)
    top_up_id = _credited_top_up(stand_db, _customer_of(stand_db, account_id))
    stand_db.execute(INSERT_ENTRY, _entry(account_id, CREDIT, "10.00", "10.00", None, top_up_id))

    with a.db_diff(stand_db, shop.ACCOUNT_ROW, (account_id,)):
        _refused(
            psycopg.errors.RestrictViolation,
            "fk_ledger_entries_account_id_accounts",
            stand_db,
            "DELETE FROM shop.accounts WHERE id = %s",
            (account_id,),
        )


def test_c13_order_with_a_debit_cannot_be_deleted(stand_db, cleanup, case):
    account_id, order_id = _ledger_owner(stand_db, cleanup, case)
    stand_db.execute(INSERT_ENTRY, _entry(account_id, DEBIT, "-15.00", "0.00", order_id, None))

    with a.db_diff(stand_db, shop.ORDER_ROW, (order_id,)):
        _refused(
            psycopg.errors.RestrictViolation,
            "fk_ledger_entries_order_id_orders",
            stand_db,
            "DELETE FROM shop.orders WHERE id = %s",
            (order_id,),
        )


def test_c14_accounts_keep_room_for_hot_balance_updates(stand_db):
    """`fillfactor = 70` (Decisions Log): set only by the revision, the model cannot show it."""
    options = stand_db.scalar("SELECT reloptions FROM pg_class WHERE oid = 'shop.accounts'::regclass")
    assert options is not None
    assert "fillfactor=70" in options, options


# ---------------------------------------------------------------- top-ups (R22 of scratchpad-top-up-webhook, 4.1)


def _top_up_row(  # noqa: PLR0913
    customer: uuid.UUID,
    *,
    amount: str = "25.50",
    status: str = "pending",
    payment_id: uuid.UUID | None = None,
    credited_via: str | None = None,
    credited_at: datetime | None = None,
    key: str | None = None,
) -> tuple[Any, ...]:
    top_up_id = uuid.uuid7()
    return (
        top_up_id,
        customer,
        key or f"qa-{top_up_id}",
        amount,
        status,
        payment_id,
        credited_via,
        credited_at,
        NOW,
        NOW,
    )


TOP_UPS_OF = "SELECT id, status, amount FROM shop.top_ups WHERE customer_id = %s"


# Each bad row breaks exactly one rule; CHECKs fire in name order (see c8): amount_positive, credit_matches_status,
# credited_via, pending_has_payment, top_up_status.
@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        pytest.param({"amount": "0.00"}, "ck_top_ups_amount_positive", id="zero_amount"),
        pytest.param({"amount": "-1.00"}, "ck_top_ups_amount_positive", id="negative_amount"),
        pytest.param({"status": "succeeded"}, "ck_top_ups_credit_matches_status", id="succeeded_not_credited"),
        pytest.param(
            {"status": "succeeded", "credited_via": "webhook"},
            "ck_top_ups_credit_matches_status",
            id="succeeded_without_credited_at",
        ),
        pytest.param(
            {"credited_via": "webhook", "credited_at": NOW}, "ck_top_ups_credit_matches_status", id="pending_credited"
        ),
        pytest.param(
            {"status": "succeeded", "credited_via": "manual", "credited_at": NOW},
            "ck_top_ups_credited_via",
            id="unknown_credited_via",
        ),
        pytest.param({"payment_id": None}, "ck_top_ups_pending_has_payment", id="pending_without_payment"),
        pytest.param({"status": "refunded"}, "ck_top_ups_top_up_status", id="unknown_status"),
    ],
)
def test_c15_top_up_row_is_consistent(stand_db, cleanup, case, row, constraint):
    """R22: the sum is positive, `succeeded` is exactly the credited one (via and moment), a pending top-up holds the
    operator's payment, the status and the channel are of their frozen sets."""
    _declared(stand_db, constraint)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    values = {"payment_id": uuid.uuid4()} | row

    with a.db_diff(stand_db, TOP_UPS_OF, (customer,)):
        _refused(psycopg.errors.CheckViolation, constraint, stand_db, INSERT_TOP_UP, _top_up_row(customer, **values))


@pytest.mark.parametrize(
    "row",
    [
        pytest.param({"status": "created"}, id="created_without_payment"),
        pytest.param({"status": "pending", "payment_id": "new"}, id="pending"),
        pytest.param(
            {"status": "succeeded", "payment_id": "new", "credited_via": "webhook", "credited_at": NOW},
            id="succeeded_via_webhook",
        ),
        # `succeeded` via `reconciliation` names the run that recovered it since 4.2
        # (ck_top_ups_recovered_matches_credit): that good neighbour is test_reconciliation_runs c13.
        pytest.param({"status": "failed"}, id="failed_without_payment"),
        pytest.param({"status": "expired", "payment_id": "new", "amount": "0.01"}, id="expired_smallest_sum"),
    ],
)
def test_c16_consistent_top_up_rows_go_in(stand_db, cleanup, case, row):
    """R22: the good neighbours of c15 — every status of the frozen set with what it must (not) hold."""
    _declared(stand_db, "ck_top_ups_credit_matches_status")
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    values = row | ({"payment_id": uuid.uuid4()} if row.get("payment_id") == "new" else {})
    good = _top_up_row(customer, **values)

    inserted = [{"id": good[0], "status": row["status"], "amount": a.ANY}]
    with a.db_diff(stand_db, TOP_UPS_OF, (customer,), inserted=inserted):
        stand_db.execute(INSERT_TOP_UP, good)


def test_c17_idempotency_key_is_unique_per_customer(stand_db, cleanup, case):
    """R22: one top-up per (customer, key) — the key of another customer is free."""
    _declared(stand_db, "uq_top_ups_customer_id_idempotency_key")
    first = shop.own_customer(stand_db, cleanup, case.unique("customer_name", "a"))
    second = shop.own_customer(stand_db, cleanup, case.unique("customer_name", "b"))
    key = case.unique("idempotency_key")
    stand_db.execute(INSERT_TOP_UP, _top_up_row(first, key=key, payment_id=uuid.uuid4()))

    with a.db_diff(stand_db, TOP_UPS_OF, (first,)):
        _refused(
            psycopg.errors.UniqueViolation,
            "uq_top_ups_customer_id_idempotency_key",
            stand_db,
            INSERT_TOP_UP,
            _top_up_row(first, key=key, payment_id=uuid.uuid4()),
        )
    twin = _top_up_row(second, key=key, payment_id=uuid.uuid4())
    with a.db_diff(stand_db, TOP_UPS_OF, (second,), inserted=[{"id": twin[0], "status": "pending", "amount": a.ANY}]):
        stand_db.execute(INSERT_TOP_UP, twin)


def test_c18_operator_payment_belongs_to_one_top_up(stand_db, cleanup, case):
    """R22: an operator's payment id is held by one top-up only."""
    _declared(stand_db, "uq_top_ups_operator_payment_id")
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    payment_id = uuid.uuid4()
    stand_db.execute(INSERT_TOP_UP, _top_up_row(customer, payment_id=payment_id))

    with a.db_diff(stand_db, TOP_UPS_OF, (customer,)):
        _refused(
            psycopg.errors.UniqueViolation,
            "uq_top_ups_operator_payment_id",
            stand_db,
            INSERT_TOP_UP,
            _top_up_row(customer, payment_id=payment_id),
        )


def test_c19_top_up_keeps_its_customer(stand_db, cleanup, case):
    """R22: FK `customer_id` RESTRICT — no top-up of an unknown customer, no deleting a customer with a top-up."""
    _declared(stand_db, "fk_top_ups_customer_id_customers")
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    stranger = uuid.uuid4()

    with a.db_diff(stand_db, TOP_UPS_OF, (stranger,)):
        _refused(
            psycopg.errors.ForeignKeyViolation,
            "fk_top_ups_customer_id_customers",
            stand_db,
            INSERT_TOP_UP,
            _top_up_row(stranger, payment_id=uuid.uuid4()),
        )
    stand_db.execute(INSERT_TOP_UP, _top_up_row(customer, payment_id=uuid.uuid4()))
    with a.db_diff(stand_db, "SELECT id, name FROM shop.customers WHERE id = %s", (customer,)):
        _refused(
            psycopg.errors.RestrictViolation,
            "fk_top_ups_customer_id_customers",
            stand_db,
            "DELETE FROM shop.customers WHERE id = %s",
            (customer,),
        )


def test_c20_credit_references_a_real_top_up_that_it_keeps(stand_db, cleanup, case):
    """R22: FK `ledger_entries.top_up_id` RESTRICT — no credit of an unknown top-up, no deleting a credited top-up."""
    _declared(stand_db, "fk_ledger_entries_top_up_id_top_ups")
    account_id, _ = _ledger_owner(stand_db, cleanup, case)
    top_up_id = _credited_top_up(stand_db, _customer_of(stand_db, account_id))

    with a.db_diff(stand_db, shop.LEDGER_OF, (account_id,)):
        _refused(
            psycopg.errors.ForeignKeyViolation,
            "fk_ledger_entries_top_up_id_top_ups",
            stand_db,
            INSERT_ENTRY,
            _entry(account_id, CREDIT, "10.00", "10.00", None, uuid.uuid4()),
        )
    stand_db.execute(INSERT_ENTRY, _entry(account_id, CREDIT, "10.00", "10.00", None, top_up_id))
    with a.db_diff(stand_db, shop.TOP_UP_ROW, (top_up_id,)):
        _refused(
            psycopg.errors.RestrictViolation,
            "fk_ledger_entries_top_up_id_top_ups",
            stand_db,
            "DELETE FROM shop.top_ups WHERE id = %s",
            (top_up_id,),
        )


# ---------------------------------------------------------------- the webhook journal (R22, D-0030)

JOURNAL_ROW = "SELECT id, event_id, signature_ok, outcome FROM shop.webhook_events WHERE id = ANY(%s)"


def _journal_rows(cleanup: Any, stand_db: Any, *rows: tuple[Any, ...]) -> list[uuid.UUID]:
    """Ids of journal rows the test writes; they are deleted after it (the journal keeps no foreign key)."""
    ids = [row[0] for row in rows]
    cleanup.add(
        f"journal rows {ids}", lambda: stand_db.execute("DELETE FROM shop.webhook_events WHERE id = ANY(%s)", (ids,))
    )
    return ids


def _journal(event_id: uuid.UUID | None, *, signature_ok: bool, outcome: str) -> tuple[Any, ...]:
    return (uuid.uuid7(), event_id, None, "payment.succeeded", signature_ok, outcome, NOW)


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        pytest.param(
            {"signature_ok": False, "outcome": "applied"}, "ck_webhook_events_unsigned_rejected", id="unsigned_applied"
        ),
        pytest.param(
            {"signature_ok": False, "outcome": "duplicate"}, "ck_webhook_events_unsigned_rejected", id="unsigned_dup"
        ),
        pytest.param(
            {"signature_ok": True, "outcome": "ignored"}, "ck_webhook_events_webhook_outcome", id="unknown_outcome"
        ),
    ],
)
def test_c21_journal_row_is_consistent(stand_db, cleanup, row, constraint):
    """R22: a request without a valid signature is only ever `rejected`; the outcome is of its frozen set."""
    _declared(stand_db, constraint)
    bad = _journal(uuid.uuid4(), **row)
    ids = _journal_rows(cleanup, stand_db, bad)

    with a.db_diff(stand_db, JOURNAL_ROW, (ids,)):
        _refused(psycopg.errors.CheckViolation, constraint, stand_db, INSERT_WEBHOOK_EVENT, bad)


def test_c22_journal_keeps_every_request_of_an_event(stand_db, cleanup):
    """R22 (D-0030): the event id is not unique — an event and its duplicate are two rows; an unsigned request has no
    event id. The good neighbours of c21."""
    _declared(stand_db, "ck_webhook_events_unsigned_rejected")
    event_id = uuid.uuid4()
    rows = (
        _journal(event_id, signature_ok=True, outcome="applied"),
        _journal(event_id, signature_ok=True, outcome="duplicate"),
        _journal(None, signature_ok=False, outcome="rejected"),
        _journal(uuid.uuid4(), signature_ok=True, outcome="late"),
    )
    ids = _journal_rows(cleanup, stand_db, *rows)

    inserted = [{"id": row[0], "event_id": row[1], "signature_ok": row[4], "outcome": row[5]} for row in rows]
    with a.db_diff(stand_db, JOURNAL_ROW, (ids,), inserted=inserted):
        for row in rows:
            stand_db.execute(INSERT_WEBHOOK_EVENT, row)
    indexes = stand_db.all(
        "SELECT indexname FROM pg_indexes WHERE schemaname = 'shop' AND tablename = ANY(%s) ORDER BY indexname",
        (["top_ups", "webhook_events"],),
    )
    assert {"ix_top_ups_customer_id_id", "ix_webhook_events_event_id"} <= {i["indexname"] for i in indexes}, indexes
