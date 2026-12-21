"""The delivery journal of the panel, the manual redelivery of an event and the merchant key on every panel entry
(W9, W11, W12 of scratchpad-paymock-webhooks § Design; D-0025, D-0026; S1: written before the code).

A manual delivery goes past the rules (D-0026): the test keeps a drop rule of its payment active and shows that the
redelivery is neither dropped nor spends it.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.support import paymock, webhooks

DELIVERY_S = 10.0
EVENT_TYPE = "payment.succeeded"

MANUAL_DELIVERIES_OF = (
    "SELECT d.id FROM paymock.webhook_deliveries d JOIN paymock.events e ON e.id = d.event_id"
    " WHERE e.payment_id = %s AND d.trigger = 'manual'"
)


def _remaining(stand_db: Any, rule_id: str) -> Any:
    row = stand_db.one(paymock.FAULT_RULE_ROW, (uuid.UUID(rule_id),))
    assert row is not None, f"rule {rule_id} has no row"
    return row["remaining"]


def _dropped_payment(request: Any, cleanup: Any, case: Any, stand_db: Any) -> tuple[Any, dict[str, Any], dict, dict]:
    """A paid payment whose event a drop rule (remaining 5, still active after it) has dropped."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    rule = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"], remaining=5)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    event = webhooks.only_event(stand_db, payment["id"])
    webhooks.only_delivery(stand_db, payment["id"], "dropped", timeout=DELIVERY_S)
    assert _remaining(stand_db, rule["id"]) == 4
    return merchant, payment, rule, event


def _matches_row(item: dict[str, Any], row: dict[str, Any], payment_id: str) -> None:
    """A DeliveryOut is the stored delivery joined with its event."""
    assert set(item) == paymock.DELIVERY_FIELDS, f"DeliveryOut fields: {sorted(item)!r}"
    assert (item["id"], item["event_id"], item["event_type"], item["payment_id"]) == (
        str(row["id"]), str(row["event_id"]), row["event_type"], payment_id,
    )
    assert (item["trigger"], item["status"], item["attempt"], item["fault"]) == (
        row["trigger"], row["status"], row["attempt"], row["fault"],
    )
    assert (item["response_code"], item["last_failure"]) == (row["response_code"], row["last_failure"])
    assert item["max_attempts"] == webhooks.max_attempts()
    for name in ("next_attempt_at", "delivered_at", "created_at", "updated_at"):
        value = item[name]
        assert (paymock.at(value) if value is not None else None) == row[name], f"{name}: {value!r} vs {row[name]!r}"


# ---------------------------------------------------------------- W9: manual redelivery


def test_c1_redeliver_sends_a_dropped_event_past_the_rules(request, cleanup, case, stand_db):
    """W9: 202 with a manual scheduled delivery; the receiver gets the event, the delivery is delivered with no fault;
    the active drop rule neither drops it nor is spent."""
    merchant, payment, rule, event = _dropped_payment(request, cleanup, case, stand_db)

    body = a.status(merchant.post(paymock.redeliver_path(event["id"])), 202)

    assert set(body) == paymock.DELIVERY_FIELDS, f"DeliveryOut fields: {sorted(body)!r}"
    assert (body["event_id"], body["event_type"], body["payment_id"]) == (str(event["id"]), EVENT_TYPE, payment["id"])
    assert (body["trigger"], body["status"], body["attempt"], body["fault"]) == ("manual", "scheduled", 0, None)
    assert body["max_attempts"] == webhooks.max_attempts()

    (got,) = webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)
    webhooks.signed(got)
    rows = webhooks.deliveries_reaching(stand_db, payment["id"], ["dropped", "delivered"], timeout=DELIVERY_S)
    manual = rows[1]
    assert str(manual["id"]) == body["id"]
    assert (manual["trigger"], manual["fault"], manual["fault_rule_id"]) == ("manual", None, None)
    assert (manual["attempt"], manual["response_code"]) == (1, 200)
    assert _remaining(stand_db, rule["id"]) == 4


def test_c2_each_redeliver_is_one_more_delivery(request, cleanup, case, stand_db):
    """W9: a second redelivery of the same event is another delivery — the receiver gets the event twice."""
    merchant, payment, rule, event = _dropped_payment(request, cleanup, case, stand_db)

    first = a.status(merchant.post(paymock.redeliver_path(event["id"])), 202)
    webhooks.wait_received(event["id"], 1, timeout=DELIVERY_S)
    second = a.status(merchant.post(paymock.redeliver_path(event["id"])), 202)

    assert first["id"] != second["id"]
    webhooks.wait_received(event["id"], 2, timeout=DELIVERY_S)
    rows = webhooks.deliveries_reaching(
        stand_db, payment["id"], ["dropped", "delivered", "delivered"], timeout=DELIVERY_S
    )
    assert [row["trigger"] for row in rows] == ["auto", "manual", "manual"]
    assert _remaining(stand_db, rule["id"]) == 4


def test_c3_redeliver_of_an_unknown_event_is_event_not_found(request, cleanup):
    """W9: an event the feed does not have — 404 event_not_found naming it."""
    event_id = str(uuid.uuid4())

    response = paymock.merchant(request, cleanup).post(paymock.redeliver_path(event_id))

    body = a.error(response, "not_found", code="event_not_found")
    assert a.field(body, "extra.event_id") == event_id


# ---------------------------------------------------------------- W11: the journal


def test_c4_journal_of_a_payment_lists_only_its_deliveries_newest_first(request, cleanup, case, stand_db):
    """W11: filtered by payment — exactly its deliveries, newest first, each the stored delivery with its event."""
    merchant, payment, _, event = _dropped_payment(request, cleanup, case, stand_db)
    other = paymock.new_payment_as(merchant, case)
    paymock.confirm(paymock.client(request, cleanup), other, paymock.CARD_SUCCESS)
    a.status(merchant.post(paymock.redeliver_path(event["id"])), 202)
    rows = webhooks.deliveries_reaching(stand_db, payment["id"], ["dropped", "delivered"], timeout=DELIVERY_S)

    body = a.status(
        merchant.get(paymock.WEBHOOK_DELIVERIES, params={"payment_id": payment["id"], "limit": 100, "offset": 0}), 200
    )

    assert set(body) == paymock.PAGE_FIELDS, f"page envelope: {body!r}"
    assert (body["limit"], body["offset"], body["total"]) == (100, 0, 2)
    items = a.is_list(body, "items")
    assert [item["id"] for item in items] == [str(rows[1]["id"]), str(rows[0]["id"])]
    for item, row in zip(items, (rows[1], rows[0]), strict=True):
        _matches_row(item, row, payment["id"])


def test_c5_journal_without_a_filter_is_a_page(request, cleanup, case, stand_db):
    """W11: without payment_id — the D-0018 envelope echoing limit and offset, at most `limit` items."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
    webhooks.only_delivery(stand_db, payment["id"], "delivered", timeout=DELIVERY_S)

    body = a.status(merchant.get(paymock.WEBHOOK_DELIVERIES, params={"limit": 2, "offset": 0}), 200)

    assert set(body) == paymock.PAGE_FIELDS, f"page envelope: {body!r}"
    assert (body["limit"], body["offset"]) == (2, 0)
    items = a.is_list(body, "items")
    assert 1 <= len(items) <= 2, items
    assert body["total"] >= 1
    for item in items:
        assert set(item) == paymock.DELIVERY_FIELDS, f"DeliveryOut fields: {sorted(item)!r}"
    stamps = [(paymock.at(item["created_at"]), item["id"]) for item in items]
    assert stamps == sorted(stamps, reverse=True), "the journal is not newest first"


# ---------------------------------------------------------------- W12: the merchant key on every panel entry


@pytest.mark.parametrize(
    ("authorization", "code"),
    [
        pytest.param(None, "api_key_missing", id="no_key"),
        pytest.param("Bearer not-the-merchant-key", "api_key_invalid", id="wrong_key"),
    ],
)
@pytest.mark.parametrize("entry", ["create_rule", "list_rules", "delete_rule", "list_deliveries", "redeliver"])
def test_c6_panel_refuses_without_the_merchant_key(request, cleanup, case, stand_db, entry, authorization, code):  # noqa: PLR0913, PLR0917
    """W12: every panel entry answers 401 with the key's code and `WWW-Authenticate: Bearer`; nothing is written."""
    merchant = paymock.merchant(request, cleanup)
    payment = paymock.new_payment_as(merchant, case)
    stranger = paymock.client(request, cleanup)
    if authorization is not None:
        stranger = stranger.with_headers(Authorization=authorization)
        cleanup.add("stranger client", stranger.close)

    if entry == "create_rule":
        response = stranger.post(paymock.FAULT_RULES, json={"mode": "drop", "payment_id": payment["id"]})
    elif entry == "list_rules":
        response = stranger.get(paymock.FAULT_RULES)
    elif entry == "delete_rule":
        rule = paymock.create_rule(merchant, mode="drop", payment_id=payment["id"])
        response = stranger.delete(paymock.fault_rule_path(rule["id"]))
    elif entry == "list_deliveries":
        response = stranger.get(paymock.WEBHOOK_DELIVERIES, params={"payment_id": payment["id"]})
    else:
        paymock.confirm(paymock.client(request, cleanup), payment, paymock.CARD_SUCCESS)
        event = webhooks.only_event(stand_db, payment["id"])
        response = stranger.post(paymock.redeliver_path(event["id"]))

    a.error(response, "unauthorized", code=code)
    assert response.headers.get("WWW-Authenticate", "").startswith("Bearer"), dict(response.headers)
    rules = stand_db.all(paymock.FAULT_RULES_OF, (uuid.UUID(payment["id"]),))
    if entry == "delete_rule":
        assert [(str(row["id"]), row["is_deleted"]) for row in rules] == [(rule["id"], False)]
    else:
        assert rules == []
    assert stand_db.all(MANUAL_DELIVERIES_OF, (uuid.UUID(payment["id"]),)) == []
