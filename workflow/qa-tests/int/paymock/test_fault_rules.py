"""Fault rules of paymock: what a rule does to the delivery of an event and the panel API of rules (W3-W6, W10 of
scratchpad-paymock-webhooks § Design; D-0025; S1: written before the code).

Every rule here names the test's own payment: a rule without `payment_id` would match the events of parallel tests
and the background `payment.expired` of the stand. Rules by type alone (W6) are proven in the domain
(qa/unit/paymock/test_faults.py, W18): the kit has no exclusive run on a shared stand. A rule is applied when the
event is written, so every rule is created before the confirm.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.support import paymock, webhooks

DELIVERY_S = 10.0
QUIET_S = 3.0
DELAY_S = 3
# The stand TTL (5 s), the expiry check every 2 s and the dispatcher.
EXPIRY_S = 15.0

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
# expires_at ahead of the wall clock: a payment past it is expired by paymock's background reconciliation (3.2),
# which writes an event and a delivery, and the row could no longer be deleted (FK RESTRICT).
INSERT_PAYMENT = (
    "INSERT INTO paymock.payments (id, merchant_id, merchant_reference, idempotency_key, client_secret, amount,"
    " currency, status, expires_at, created_at, updated_at)"
    " VALUES (%s, %s, %s, %s, %s, 12.50, 'USD', 'requires_payment', %s, %s, %s)"
)


def _rule_row(stand_db: Any, rule_id: str) -> dict[str, Any]:
    row = stand_db.one(paymock.FAULT_RULE_ROW, (uuid.UUID(rule_id),))
    assert row is not None, f"rule {rule_id} has no row"
    return row


def _listed(api: Any) -> dict[str, dict[str, Any]]:
    body = a.status(api.get(paymock.FAULT_RULES, params={"limit": 100, "offset": 0}), 200)
    assert set(body) == paymock.PAGE_FIELDS, f"page envelope: {body!r}"
    return {item["id"]: item for item in a.is_list(body, "items")}


def _rules_of(stand_db: Any, payment_id: str) -> list[dict[str, Any]]:
    return stand_db.all(paymock.FAULT_RULES_OF, (uuid.UUID(payment_id),))


# ---------------------------------------------------------------- W3: drop


def test_c1_drop_rule_drops_the_delivery_and_spends_itself(request, cleanup, case, stand_db):
    """W3: a drop rule of the payment with remaining 1 — the delivery is dropped, never attempted, the receiver gets
    nothing; the rule's remaining becomes 0 and it stays listed."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    rule = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"], remaining=1)

    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])

    row = webhooks.only_delivery(stand_db, payment["id"], "dropped", timeout=DELIVERY_S)
    assert (row["event_id"], row["trigger"], row["fault"], row["fault_rule_id"]) == (
        event["id"], "auto", "drop", uuid.UUID(rule["id"]),
    )
    assert (row["attempt"], row["next_attempt_at"], row["delivered_at"], row["response_code"]) == (0, None, None, None)
    time.sleep(QUIET_S)
    assert webhooks.received(event["id"]) == [], "a dropped event reached the receiver"

    assert _rule_row(stand_db, rule["id"])["remaining"] == 0
    listed = _listed(merchant)
    assert rule["id"] in listed, "a spent rule disappeared from the list"
    assert listed[rule["id"]]["remaining"] == 0


# ---------------------------------------------------------------- W4: delay


def test_c2_delay_rule_holds_the_first_attempt_back(request, cleanup, case, stand_db):
    """W4: a delay rule of 3 s — the first POST comes no earlier than the event + 3 s, then the delivery is
    delivered and remembers the fault."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    rule = paymock.create_rule(merchant, mode="delay", delay_s=DELAY_S, payment_id=payment["id"])

    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])

    (got,) = webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S + DELAY_S)
    held = got["received_at"] - event["created_at"].timestamp()
    assert held >= DELAY_S, f"first attempt {held:.2f}s after the event, rule delays {DELAY_S}s"

    row = webhooks.only_delivery(stand_db, payment["id"], "delivered", timeout=DELIVERY_S)
    assert (row["fault"], row["fault_rule_id"], row["attempt"], row["response_code"]) == (
        "delay", uuid.UUID(rule["id"]), 1, 200,
    )


# ---------------------------------------------------------------- W5: which rule applies


def test_c3_more_specific_rule_wins_and_the_other_is_not_spent(request, cleanup, case, stand_db):
    """W5: payment + type beats payment alone even when created later; only the applied rule is spent."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    broad = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"], remaining=3)
    narrow = paymock.create_rule(
        merchant, mode="deliver", payment_id=payment["id"], event_type="payment.succeeded", remaining=3
    )

    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])

    webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)
    row = webhooks.only_delivery(stand_db, payment["id"], "delivered", timeout=DELIVERY_S)
    assert (row["fault"], row["fault_rule_id"]) == ("deliver", uuid.UUID(narrow["id"]))
    assert _rule_row(stand_db, narrow["id"])["remaining"] == 2
    assert _rule_row(stand_db, broad["id"])["remaining"] == 3


def test_c4_of_equally_specific_rules_the_older_wins(request, cleanup, case, stand_db):
    """W5: with the same specificity the rule created first applies; the newer one is not spent."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    older = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"], remaining=3)
    newer = paymock.create_rule(merchant, mode="deliver", payment_id=payment["id"], remaining=3)

    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])

    row = webhooks.only_delivery(stand_db, payment["id"], "dropped", timeout=DELIVERY_S)
    assert (row["fault"], row["fault_rule_id"]) == ("drop", uuid.UUID(older["id"]))
    assert _rule_row(stand_db, older["id"])["remaining"] == 2
    assert _rule_row(stand_db, newer["id"])["remaining"] == 3
    time.sleep(QUIET_S)
    assert webhooks.received(event["id"]) == []


# ---------------------------------------------------------------- W6: a rule without a count


@pytest.mark.parametrize("outcome", ["succeeded", "expired"])
def test_c5_rule_without_remaining_applies_without_being_spent(request, cleanup, case, stand_db, outcome):
    """W6: remaining null is unlimited — the rule drops the payment's event, succeeded or expired alike, and keeps
    remaining null."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    rule = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"])
    assert rule["remaining"] is None, rule

    if outcome == "succeeded":
        paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    row = webhooks.only_delivery(stand_db, payment["id"], "dropped", timeout=EXPIRY_S)
    event = webhooks.only_event(stand_db, payment["id"])
    assert event["type"] == f"payment.{outcome}"
    assert (row["fault"], row["fault_rule_id"]) == ("drop", uuid.UUID(rule["id"]))
    assert _rule_row(stand_db, rule["id"])["remaining"] is None


# ---------------------------------------------------------------- W10: the rules API


def test_c6_rule_is_created_with_its_fields_and_stored(request, cleanup, case, stand_db):
    """W10: 201 with FaultRuleOut; the row holds the same values, not deleted."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    body = {"mode": "delay", "delay_s": 30, "remaining": 3, "event_type": "payment.succeeded",
            "payment_id": payment["id"]}

    rule = paymock.create_rule(merchant, **body)

    assert set(rule) == paymock.FAULT_RULE_FIELDS, f"FaultRuleOut fields: {sorted(rule)!r}"
    assert {name: rule[name] for name in body} == body
    row = _rule_row(stand_db, rule["id"])
    assert (row["mode"], row["delay_s"], row["remaining"], row["event_type"], str(row["payment_id"])) == (
        "delay", 30, 3, "payment.succeeded", payment["id"],
    )
    assert (row["is_deleted"], row["deleted_at"]) == (False, None)
    assert paymock.at(rule["created_at"]) == row["created_at"]


def test_c7_minimal_rule_matches_every_event_of_the_payment_without_end(request, cleanup, case):
    """W10: only mode and payment — delay_s, remaining and event_type come back null."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)

    rule = paymock.create_rule(merchant, mode="deliver", payment_id=payment["id"])

    assert (rule["mode"], rule["delay_s"], rule["remaining"], rule["event_type"], rule["payment_id"]) == (
        "deliver", None, None, None, payment["id"],
    )


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"mode": "delay"}, id="delay_without_delay_s"),
        pytest.param({"mode": "drop", "delay_s": 5}, id="drop_with_delay_s"),
        pytest.param({"mode": "deliver", "delay_s": 5}, id="deliver_with_delay_s"),
    ],
)
def test_c8_delay_s_belongs_to_delay_only(request, cleanup, case, stand_db, body):
    """W10: delay needs delay_s and only delay takes it — 422 fault_rule_invalid naming the field; nothing stored."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)

    response = merchant.post(paymock.FAULT_RULES, json=body | {"payment_id": payment["id"]})

    refused = a.error(response, "business", code="fault_rule_invalid")
    assert a.field(refused, "extra.field") == "delay_s"
    assert _rules_of(stand_db, payment["id"]) == []


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"mode": "drop", "remaining": 0}, id="remaining_0"),
        pytest.param({"mode": "drop", "remaining": 1001}, id="remaining_1001"),
        pytest.param({"mode": "delay", "delay_s": 0}, id="delay_s_0"),
        pytest.param({"mode": "delay", "delay_s": 3601}, id="delay_s_3601"),
        pytest.param({"mode": "explode"}, id="unknown_mode"),
        pytest.param({"mode": "drop", "event_type": "payment.refunded"}, id="unknown_event_type"),
        pytest.param({"mode": "drop", "note": "x"}, id="extra_field"),
        pytest.param({"payment_id": None}, id="no_mode"),
    ],
)
def test_c9_out_of_schema_rule_is_validation_failed(request, cleanup, case, stand_db, body):
    """W10: bounds, enums and extra fields are the schema's — 422 validation_failed; nothing stored."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)

    response = merchant.post(paymock.FAULT_RULES, json={"payment_id": payment["id"]} | body)

    a.error(response, "validation")
    # `no_mode` sends payment_id null: the stored rules of the test's payment stay empty all the same.
    assert _rules_of(stand_db, payment["id"]) == []


def test_c10_bounds_are_accepted(request, cleanup, case, stand_db):
    """W10: delay_s 1 and 3600, remaining 1 and 1000 are inside the bounds."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)

    made = [
        paymock.create_rule(merchant, mode="delay", delay_s=1, remaining=1, payment_id=payment["id"]),
        paymock.create_rule(merchant, mode="delay", delay_s=3600, remaining=1000, payment_id=payment["id"]),
    ]

    assert [(rule["delay_s"], rule["remaining"]) for rule in made] == [(1, 1), (3600, 1000)]
    assert len(_rules_of(stand_db, payment["id"])) == 2


def test_c11_unknown_payment_is_payment_not_found(request, cleanup, stand_db):
    """W10: a payment the operator does not have — 404 payment_not_found naming it; nothing stored."""
    payment_id = str(uuid.uuid4())

    response = paymock.merchant(request, cleanup).post(
        paymock.FAULT_RULES, json={"mode": "drop", "payment_id": payment_id}
    )

    body = a.error(response, "not_found", code="payment_not_found")
    assert a.field(body, "extra.payment_id") == payment_id
    assert _rules_of(stand_db, payment_id) == []


def test_c12_another_merchants_payment_is_payment_not_found(request, cleanup, stand_db):
    """W10: the payment of another merchant reads as missing — 404 payment_not_found; nothing stored."""
    other_merchant, payment_id = uuid.uuid4(), uuid.uuid4()
    stand_db.execute(
        INSERT_PAYMENT,
        (payment_id, other_merchant, f"QA-{uuid.uuid4().hex[:12]}", f"QA-{uuid.uuid4().hex}",
         "qa-other-merchants-secret", datetime.now(UTC) + timedelta(minutes=30), NOW, NOW),
    )
    cleanup.add(
        f"payment {payment_id}", lambda: stand_db.execute("DELETE FROM paymock.payments WHERE id = %s", (payment_id,))
    )

    response = paymock.merchant(request, cleanup).post(
        paymock.FAULT_RULES, json={"mode": "drop", "payment_id": str(payment_id)}
    )

    body = a.error(response, "not_found", code="payment_not_found")
    assert a.field(body, "extra.payment_id") == str(payment_id)
    assert _rules_of(stand_db, str(payment_id)) == []


def test_c13_deleted_rule_is_soft_deleted_and_a_second_delete_is_not_found(request, cleanup, case, stand_db):
    """W10: DELETE — 204, the row stays with is_deleted and deleted_at; the same DELETE again and an unknown id are
    404 fault_rule_not_found naming the id."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    rule = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"])

    gone = merchant.delete(paymock.fault_rule_path(rule["id"]))

    assert gone.status_code == 204, f"DELETE: HTTP {gone.status_code}, body={gone.text!r}"
    row = _rule_row(stand_db, rule["id"])
    assert row["is_deleted"] is True, row
    assert row["deleted_at"] is not None, row
    with a.db_diff(stand_db, paymock.FAULT_RULE_ROW, (uuid.UUID(rule["id"]),)):
        again = merchant.delete(paymock.fault_rule_path(rule["id"]))
    body = a.error(again, "not_found", code="fault_rule_not_found")
    assert a.field(body, "extra.rule_id") == rule["id"]

    unknown = str(uuid.uuid4())
    body = a.error(merchant.delete(paymock.fault_rule_path(unknown)), "not_found", code="fault_rule_not_found")
    assert a.field(body, "extra.rule_id") == unknown


def test_c14_deleted_rule_is_neither_applied_nor_listed(request, cleanup, case, stand_db):
    """W10: after DELETE the rule is out of the list and the payment's event is delivered as if it never existed."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    rule = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"])
    gone = merchant.delete(paymock.fault_rule_path(rule["id"]))
    assert gone.status_code == 204, f"DELETE: HTTP {gone.status_code}, body={gone.text!r}"

    assert rule["id"] not in _listed(merchant)

    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])
    webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)
    row = webhooks.only_delivery(stand_db, payment["id"], "delivered", timeout=DELIVERY_S)
    assert (row["fault"], row["fault_rule_id"]) == (None, None)
    assert _rule_row(stand_db, rule["id"])["remaining"] is None


def test_c15_list_is_a_page_with_newest_first(request, cleanup, case):
    """W10: GET /fault-rules — the D-0018 envelope echoing limit and offset, newest first."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    first = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"])
    second = paymock.create_rule(merchant, mode="deliver", payment_id=payment["id"])

    body = a.status(merchant.get(paymock.FAULT_RULES, params={"limit": 100, "offset": 0}), 200)

    assert set(body) == paymock.PAGE_FIELDS, f"page envelope: {body!r}"
    assert (body["limit"], body["offset"]) == (100, 0)
    items = a.is_list(body, "items")
    ids = [item["id"] for item in items]
    assert second["id"] in ids, "a new rule is not on the first page"
    assert first["id"] in ids, "a new rule is not on the first page"
    assert ids.index(second["id"]) < ids.index(first["id"]), "the list is not newest first"
    assert body["total"] >= 2
    for item in items:
        assert set(item) == paymock.FAULT_RULE_FIELDS, f"FaultRuleOut fields: {sorted(item)!r}"
    assert items[ids.index(second["id"])] == second
