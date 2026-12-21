"""The shop's receiver of the operator's webhook: the signature, the outcome of an event and its effect on the top-up,
the balance, the ledger, the inbox and the journal (R13-R18 of scratchpad-top-up-webhook § Design «Правила для S1»;
D-0030; S1: written before the code).

The tests sign their events themselves with the stand secret (`webhooks.sign`, own HMAC) and post them straight to
qa-shop. The top-up is seeded in the store (`shop.seed_top_up`) with a payment id of the test's own: a top-up made
through the API has a real payment whose expiry would send its own event in the middle of the test. Each test first
asserts `shop.top_ups_served` — on a stand without the feature it fails there, on behaviour, before any row is seeded.

Rows of the journal are kept (append-only, like the paymock feed); slices are keyed by the test's own event id. A
request without a valid signature has no trusted event id: those rows are read by `signature_ok = false` since the
test began, and only test c1 sends such requests (its cases run one after another), so the slice is the test's alone.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from decimal import Decimal
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB
from qa.kit.http import Api
from qa.support import shop, webhooks

AMOUNT = "25.50"
SUCCEEDED = "payment.succeeded"
FAILED = "payment.failed"
EXPIRED = "payment.expired"
UNSIGNED_SINCE = (
    "SELECT id, signature_ok, outcome FROM shop.webhook_events WHERE NOT signature_ok AND received_at >= %s"
)
NOT_AN_EVENT_SINCE = (
    "SELECT id, event_id, signature_ok, outcome FROM shop.webhook_events"
    " WHERE event_id IS NULL AND signature_ok AND received_at >= %s"
)


def _holder(api: Api, stand_db: StandDB, cleanup: Any, case: Any) -> tuple[uuid.UUID, uuid.UUID]:
    """A customer of the test's own with an empty account (crediting locks it); (customer, account)."""
    shop.top_ups_served(api)
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name"))
    return customer, shop.own_account(stand_db, cleanup, customer, "0.00")


def _seeded(stand_db: StandDB, customer: uuid.UUID, status: str = "pending") -> tuple[uuid.UUID, uuid.UUID]:
    """A top-up of 25.50 in `status` and the operator's payment id it has (or will have, from `created`)."""
    payment_id = uuid.uuid4()
    held = None if status == "created" else payment_id
    return shop.seed_top_up(stand_db, customer, AMOUNT, status=status, payment_id=held), payment_id


@contextmanager
def _no_effect(stand_db: StandDB, account: uuid.UUID, top_up_id: uuid.UUID) -> Iterator[None]:
    """The top-up, the account and its ledger are exactly as before the call."""
    with ExitStack() as stack:
        stack.enter_context(a.db_diff(stand_db, shop.TOP_UP_ROW, (top_up_id,)))
        stack.enter_context(a.db_diff(stand_db, shop.ACCOUNT_ROW, (account,)))
        stack.enter_context(a.db_diff(stand_db, shop.LEDGER_OF, (account,)))
        yield


def _journal_row(event_id: uuid.UUID, payment_id: uuid.UUID | None, event_type: str | None, outcome: str) -> dict:
    return {
        "id": a.ANY,
        "event_id": event_id,
        "payment_id": payment_id,
        "type": event_type,
        "signature_ok": True,
        "outcome": outcome,
    }


def _outcome(response: Any, outcome: str) -> None:
    assert a.status(response, 200) == {"outcome": outcome}


# ---------------------------------------------------------------- R13: the signature


def _bad_signatures(raw: bytes) -> list[tuple[str, str | None]]:
    now = int(time.time())
    return [
        ("missing", None),
        ("malformed", "garbage"),
        ("older_than_300_s", webhooks.sign(raw, timestamp=now - 600)),
        ("wrong_secret", webhooks.sign(raw, secret_value="whsec_not_the_stand_secret_0001")),  # noqa: S106 — not a credential
    ]


def test_c1_unsigned_event_is_refused_journaled_and_changes_nothing(api, stand_db, cleanup, case):
    """R13: no header, a malformed one, a stamp older than 300 s, a wrong secret — 400 `webhook_signature_invalid`
    without the reason; one journal row `signature_ok = false, rejected` per request; the top-up, the balance, the
    ledger and the inbox as they were. The cases run in this one test: see the module doc."""
    customer, account = _holder(api, stand_db, cleanup, case)
    top_up_id, payment_id = _seeded(stand_db, customer)
    event_id, raw = webhooks.event(SUCCEEDED, reference=str(top_up_id), payment_id=payment_id)
    since = stand_db.scalar("SELECT now()")

    for name, signature in _bad_signatures(raw):
        with (
            _no_effect(stand_db, account, top_up_id),
            a.db_diff(stand_db, shop.INBOX_OF, (event_id,)),
            a.db_diff(
                stand_db,
                UNSIGNED_SINCE,
                (since,),
                inserted=[{"id": a.ANY, "signature_ok": False, "outcome": "rejected"}],
            ),
        ):
            response = webhooks.post_to_shop(api, raw, signature)

        body = a.status(response, 400)
        assert body.get("code") == "webhook_signature_invalid", f"{name}: {body!r}"
        assert "reason" not in (body.get("extra") or {}), f"{name}: the reason goes to the log only: {body!r}"
    assert stand_db.all(shop.JOURNAL_OF, (event_id,)) == [], "an unsigned event id is not trusted as the event's"


# ---------------------------------------------------------------- R14: payment.succeeded credits the top-up


def test_c2_succeeded_event_credits_the_pending_top_up_once(api, stand_db, cleanup, case):
    """R14: 200 `applied`; the top-up `succeeded` via webhook with its moment; one `topup_credit` entry of the sum;
    the balance raised by it (I1); the inbox mark and the journal row of the event."""
    customer, account = _holder(api, stand_db, cleanup, case)
    top_up_id, payment_id = _seeded(stand_db, customer)
    event_id, raw = webhooks.event(SUCCEEDED, reference=str(top_up_id), payment_id=payment_id)

    with (
        a.db_diff(
            stand_db,
            shop.TOP_UP_ROW,
            (top_up_id,),
            changed={
                top_up_id: {
                    "status": "succeeded",
                    "credited_via": "webhook",
                    "credited_at": a.ANY,
                }
            },
        ),
        a.db_diff(
            stand_db,
            shop.LEDGER_OF,
            (account,),
            inserted=[
                {
                    "id": a.ANY,
                    "account_id": account,
                    "kind": "topup_credit",
                    "amount": Decimal(AMOUNT),
                    "balance_after": Decimal(AMOUNT),
                    "order_id": None,
                    "top_up_id": top_up_id,
                    "created_at": a.ANY,
                }
            ],
        ),
        a.db_diff(stand_db, shop.ACCOUNT_ROW, (account,), changed={account: {"balance": Decimal(AMOUNT)}}),
        a.db_diff(stand_db, shop.INBOX_OF, (event_id,), inserted=[{"id": event_id, "consumer": shop.INBOX_CONSUMER}]),
        a.db_diff(
            stand_db, shop.JOURNAL_OF, (event_id,), inserted=[_journal_row(event_id, payment_id, SUCCEEDED, "applied")]
        ),
    ):
        _outcome(webhooks.post_to_shop(api, raw, webhooks.sign(raw)), "applied")

    a.money(
        stand_db.scalar("SELECT coalesce(sum(amount), 0) FROM shop.ledger_entries WHERE account_id = %s", (account,)),
        AMOUNT,
    )
    # The owner sees it the way the client reads it.
    seen = a.status(shop.as_customer(api, customer).get(shop.top_up_path(top_up_id)), 200)
    assert (seen["status"], seen["credited_via"]) == ("succeeded", "webhook"), seen
    assert seen["credited_at"] is not None, seen


# ---------------------------------------------------------------- R15: the same event again


def test_c3_same_event_again_is_a_duplicate_without_a_second_credit(api, stand_db, cleanup, case):
    """R15 (D-0030): the same body with a fresh signature — 200 `duplicate`; the balance, the ledger and the top-up as
    after the first; a second journal row under the same event id."""
    customer, account = _holder(api, stand_db, cleanup, case)
    top_up_id, payment_id = _seeded(stand_db, customer)
    event_id, raw = webhooks.event(SUCCEEDED, reference=str(top_up_id), payment_id=payment_id)
    _outcome(webhooks.post_to_shop(api, raw, webhooks.sign(raw, timestamp=int(time.time()) - 1)), "applied")

    with (
        _no_effect(stand_db, account, top_up_id),
        a.db_diff(stand_db, shop.INBOX_OF, (event_id,)),
        a.db_diff(
            stand_db,
            shop.JOURNAL_OF,
            (event_id,),
            inserted=[_journal_row(event_id, payment_id, SUCCEEDED, "duplicate")],
        ),
    ):
        _outcome(webhooks.post_to_shop(api, raw, webhooks.sign(raw)), "duplicate")

    a.money(stand_db.scalar("SELECT balance FROM shop.accounts WHERE id = %s", (account,)), AMOUNT)
    assert len(stand_db.all(shop.JOURNAL_OF, (event_id,))) == 2


# ---------------------------------------------------------------- R16: failed and expired


@pytest.mark.parametrize(
    ("event_type", "status"), [(FAILED, "failed"), (EXPIRED, "expired")], ids=["failed", "expired"]
)
@pytest.mark.parametrize("before", ["pending", "created"])
def test_c4_failed_or_expired_event_closes_the_top_up_without_money(  # noqa: PLR0913, PLR0917
    api, stand_db, cleanup, case, event_type, status, before
):
    """R16: `payment.failed` → `failed`, `payment.expired` → `expired`, both `applied`, no entry and the balance as
    was; from `created` too, where the event's payment id fills `operator_payment_id`."""
    customer, account = _holder(api, stand_db, cleanup, case)
    top_up_id, payment_id = _seeded(stand_db, customer, before)
    event_id, raw = webhooks.event(event_type, reference=str(top_up_id), payment_id=payment_id)
    changed = {"status": status} | ({"operator_payment_id": payment_id} if before == "created" else {})

    with (
        a.db_diff(stand_db, shop.TOP_UP_ROW, (top_up_id,), changed={top_up_id: changed}),
        a.db_diff(stand_db, shop.ACCOUNT_ROW, (account,)),
        a.db_diff(stand_db, shop.LEDGER_OF, (account,)),
        a.db_diff(
            stand_db, shop.JOURNAL_OF, (event_id,), inserted=[_journal_row(event_id, payment_id, event_type, "applied")]
        ),
    ):
        _outcome(webhooks.post_to_shop(api, raw, webhooks.sign(raw)), "applied")


# ---------------------------------------------------------------- R17: signed, but not for a top-up of ours


REJECTED = [
    pytest.param({"reference": "unknown_top_up"}, id="unknown_reference"),
    pytest.param({"reference": "order-12345"}, id="reference_not_uuid"),
    pytest.param({"amount": "25.49"}, id="amount_differs"),
    pytest.param({"currency": "EUR"}, id="currency_differs"),
    pytest.param({"event_type": "payment.refunded"}, id="unknown_type"),
]


@pytest.mark.parametrize("change", REJECTED)
def test_c5_signed_event_that_does_not_fit_a_top_up_is_rejected_without_effect(api, stand_db, cleanup, case, change):
    """R17: an unknown or non-UUID reference, another sum or currency, an unknown type — 200 `rejected` (the operator
    must not retry), `signature_ok = true`, the top-up, the balance and the ledger as they were; the journal keeps the
    raw type."""
    customer, account = _holder(api, stand_db, cleanup, case)
    top_up_id, payment_id = _seeded(stand_db, customer)
    reference = change.get("reference", str(top_up_id))
    if reference == "unknown_top_up":
        reference = str(uuid.uuid7())
    event_type = change.get("event_type", SUCCEEDED)
    event_id, raw = webhooks.event(
        event_type,
        reference=reference,
        payment_id=payment_id,
        amount=change.get("amount", AMOUNT),
        currency=change.get("currency", "USD"),
    )

    with (
        _no_effect(stand_db, account, top_up_id),
        a.db_diff(
            stand_db,
            shop.JOURNAL_OF,
            (event_id,),
            inserted=[_journal_row(event_id, payment_id, event_type, "rejected")],
        ),
    ):
        _outcome(webhooks.post_to_shop(api, raw, webhooks.sign(raw)), "rejected")


def test_c6_signed_body_that_is_not_an_event_is_rejected_without_effect(api, stand_db, cleanup, case):
    """R17: a signed body that is not an event (JSON of another shape, not JSON) — 200 `rejected`, one journal row
    with `signature_ok = true` and no event id each; nothing else changes. The bodies run in this one test: their rows
    have no event id to key them by (module doc)."""
    customer, account = _holder(api, stand_db, cleanup, case)
    top_up_id, _ = _seeded(stand_db, customer)
    since = stand_db.scalar("SELECT now()")

    for raw in (b'{"hello":"world"}', b"not json at all"):
        with (
            _no_effect(stand_db, account, top_up_id),
            a.db_diff(
                stand_db,
                NOT_AN_EVENT_SINCE,
                (since,),
                inserted=[{"id": a.ANY, "event_id": None, "signature_ok": True, "outcome": "rejected"}],
            ),
        ):
            _outcome(webhooks.post_to_shop(api, raw, webhooks.sign(raw)), "rejected")


# ---------------------------------------------------------------- R18: an event after the end


@pytest.mark.parametrize("final", ["succeeded", "failed", "expired"])
@pytest.mark.parametrize("event_type", [SUCCEEDED, FAILED], ids=["succeeded_event", "failed_event"])
def test_c7_new_event_about_a_finished_top_up_is_late_without_effect(  # noqa: PLR0913, PLR0917
    api, stand_db, cleanup, case, final, event_type
):
    """R18: a new event (its own id) about a top-up already `succeeded`, `failed` or `expired` — 200 `late`; the
    top-up, the balance and the ledger as they were."""
    customer, account = _holder(api, stand_db, cleanup, case)
    top_up_id, payment_id = _seeded(stand_db, customer, final)
    event_id, raw = webhooks.event(event_type, reference=str(top_up_id), payment_id=payment_id)

    with (
        _no_effect(stand_db, account, top_up_id),
        a.db_diff(
            stand_db, shop.JOURNAL_OF, (event_id,), inserted=[_journal_row(event_id, payment_id, event_type, "late")]
        ),
    ):
        _outcome(webhooks.post_to_shop(api, raw, webhooks.sign(raw)), "late")
