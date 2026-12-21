"""Webhook delivery aggregate of paymock (W19 of scratchpad-paymock-webhooks § Design «Домен»): planning a delivery
from the rule that applies, the manual delivery, the outcome of an attempt, the retry schedule, the status machine.

S1: written before `paymock.domain.deliveries` exists, so this file is not in the red record (a missing module is a
collection error, not a red); `make mutate` over `paymock/domain/deliveries.py` proves it can fail.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from paymock.domain.deliveries import (
    TRANSITIONS,
    DeliveryFailure,
    DeliveryStatus,
    DeliveryTrigger,
    RetrySchedule,
    WebhookDelivery,
)
from paymock.domain.faults import FaultMode, FaultRule
from qa.kit.plugin import transition_matrix

from paymock.domain.errors import DeliveryStatusConflictError

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
DEFAULT_PAUSES = [10, 60, 300, 1800]

STATES = ["scheduled", "delivered", "failed", "dropped"]
COMMANDS = ["success", "failure"]
ALLOWED = {("scheduled", "success"): "delivered", ("scheduled", "failure"): "scheduled"}


def _rule(mode: FaultMode, delay_s: int | None = None) -> FaultRule:
    return FaultRule.create(
        rule_id=uuid.uuid4(), mode=mode, delay_s=delay_s, remaining=None, event_type=None, payment_id=None, now=NOW
    )


def _planned(rule: FaultRule | None = None) -> WebhookDelivery:
    return WebhookDelivery.plan(delivery_id=uuid.uuid4(), event_id=uuid.uuid4(), rule=rule, now=NOW)


def _fields(delivery: WebhookDelivery) -> dict[str, Any]:
    return {
        "trigger": str(delivery.trigger),
        "status": str(delivery.status),
        "fault": None if delivery.fault is None else str(delivery.fault),
        "fault_rule_id": delivery.fault_rule_id,
        "attempt": delivery.attempt,
        "response_code": delivery.response_code,
        "last_failure": None if delivery.last_failure is None else str(delivery.last_failure),
        "next_attempt_at": delivery.next_attempt_at,
        "delivered_at": delivery.delivered_at,
    }


def _fail(delivery: WebhookDelivery, now: datetime, schedule: RetrySchedule | None = None) -> None:
    delivery.record_failure(
        failure=DeliveryFailure.HTTP_STATUS, code=503, now=now, schedule=schedule or RetrySchedule()
    )


def _in(state: str) -> WebhookDelivery:
    if state == "dropped":
        return _planned(_rule(FaultMode.DROP))
    delivery = _planned()
    if state == "delivered":
        delivery.record_success(code=200, now=NOW)
    elif state == "failed":
        schedule = RetrySchedule(delays_s=())
        _fail(delivery, NOW, schedule)
    return delivery


# ---------------------------------------------------------------- vocabulary and schedule


def test_c1_statuses_triggers_failures_are_the_designed_ones():
    assert {str(item) for item in DeliveryStatus} == {"scheduled", "delivered", "failed", "dropped"}
    assert {str(item) for item in DeliveryTrigger} == {"auto", "manual"}
    assert {str(item) for item in DeliveryFailure} == {"timeout", "connection_error", "http_status"}


def test_c2_only_scheduled_moves_and_the_rest_are_final():
    moves = {str(state): {str(target) for target in targets} for state, targets in TRANSITIONS.items() if targets}

    assert moves == {"scheduled": {"scheduled", "delivered", "failed"}}


def test_c3_default_schedule_is_five_attempts_with_growing_pauses():
    schedule = RetrySchedule()

    assert schedule.max_attempts == 5
    assert [schedule.next_after(attempt) for attempt in range(1, 6)] == [*DEFAULT_PAUSES, None]


def test_c4_schedule_follows_its_pauses():
    schedule = RetrySchedule(delays_s=(1, 2))

    assert schedule.max_attempts == 3
    assert [schedule.next_after(attempt) for attempt in (1, 2, 3)] == [1, 2, None]
    assert RetrySchedule(delays_s=()).max_attempts == 1
    assert RetrySchedule(delays_s=()).next_after(1) is None


# ---------------------------------------------------------------- plan and manual


def test_c5_plan_without_a_rule_is_due_now():
    event_id, delivery_id = uuid.uuid4(), uuid.uuid4()

    delivery = WebhookDelivery.plan(delivery_id=delivery_id, event_id=event_id, rule=None, now=NOW)

    assert (delivery.id, delivery.event_id) == (delivery_id, event_id)
    assert _fields(delivery) == {
        "trigger": "auto", "status": "scheduled", "fault": None, "fault_rule_id": None, "attempt": 0,
        "response_code": None, "last_failure": None, "next_attempt_at": NOW, "delivered_at": None,
    }
    assert (delivery.created_at, delivery.updated_at) == (NOW, NOW)


@pytest.mark.parametrize(
    ("mode", "delay_s", "status", "next_attempt_at"),
    [
        pytest.param(FaultMode.DELIVER, None, "scheduled", NOW, id="deliver"),
        pytest.param(FaultMode.DELAY, 45, "scheduled", NOW + timedelta(seconds=45), id="delay"),
        pytest.param(FaultMode.DROP, None, "dropped", None, id="drop"),
    ],
)
def test_c6_plan_follows_the_rule(mode, delay_s, status, next_attempt_at):
    rule = _rule(mode, delay_s)

    delivery = _planned(rule)

    assert _fields(delivery) == {
        "trigger": "auto", "status": status, "fault": str(mode), "fault_rule_id": rule.id, "attempt": 0,
        "response_code": None, "last_failure": None, "next_attempt_at": next_attempt_at, "delivered_at": None,
    }


def test_c7_manual_delivery_is_due_now_without_a_rule():
    event_id, delivery_id = uuid.uuid4(), uuid.uuid4()

    delivery = WebhookDelivery.manual(delivery_id=delivery_id, event_id=event_id, now=NOW)

    assert (delivery.id, delivery.event_id) == (delivery_id, event_id)
    assert _fields(delivery) == {
        "trigger": "manual", "status": "scheduled", "fault": None, "fault_rule_id": None, "attempt": 0,
        "response_code": None, "last_failure": None, "next_attempt_at": NOW, "delivered_at": None,
    }


def test_c8_claim_leases_the_attempt_until_the_given_moment():
    delivery = _planned()
    lease = NOW + timedelta(seconds=35)

    delivery.claim(lease_until=lease)

    assert (str(delivery.status), delivery.attempt, delivery.next_attempt_at) == ("scheduled", 0, lease)


# ---------------------------------------------------------------- outcomes of an attempt


def test_c9_success_delivers_after_one_attempt():
    delivery = _planned()
    later = NOW + timedelta(seconds=2)

    delivery.record_success(code=204, now=later)

    assert _fields(delivery) == {
        "trigger": "auto", "status": "delivered", "fault": None, "fault_rule_id": None, "attempt": 1,
        "response_code": 204, "last_failure": None, "next_attempt_at": None, "delivered_at": later,
    }


def test_c10_failures_follow_the_schedule_until_the_last_attempt_fails():
    delivery = _planned()
    schedule = RetrySchedule()
    moment = NOW

    for attempt, pause in enumerate(DEFAULT_PAUSES, start=1):
        _fail(delivery, moment, schedule)
        assert (str(delivery.status), delivery.attempt) == ("scheduled", attempt)
        assert delivery.next_attempt_at == moment + timedelta(seconds=pause)
        assert (delivery.response_code, str(delivery.last_failure)) == (503, "http_status")
        moment = delivery.next_attempt_at

    _fail(delivery, moment, schedule)

    assert _fields(delivery) == {
        "trigger": "auto", "status": "failed", "fault": None, "fault_rule_id": None, "attempt": 5,
        "response_code": 503, "last_failure": "http_status", "next_attempt_at": None, "delivered_at": None,
    }


@pytest.mark.parametrize("failure", [DeliveryFailure.TIMEOUT, DeliveryFailure.CONNECTION_ERROR])
def test_c11_failure_without_a_response_has_no_code(failure):
    delivery = _planned()

    delivery.record_failure(failure=failure, code=None, now=NOW, schedule=RetrySchedule())

    assert (str(delivery.status), delivery.attempt, delivery.response_code) == ("scheduled", 1, None)
    assert delivery.last_failure == failure
    assert delivery.next_attempt_at == NOW + timedelta(seconds=DEFAULT_PAUSES[0])


def test_c12_success_after_failures_clears_the_failure():
    delivery = _planned()
    _fail(delivery, NOW)
    later = NOW + timedelta(seconds=11)

    delivery.record_success(code=200, now=later)

    assert (str(delivery.status), delivery.attempt, delivery.response_code) == ("delivered", 2, 200)
    assert (delivery.last_failure, delivery.next_attempt_at, delivery.delivered_at) == (None, None, later)


@pytest.mark.parametrize(("state", "command", "target"), transition_matrix(STATES, COMMANDS, ALLOWED))
def test_c13_transition_matrix(state, command, target):
    """Every (status, outcome) cell: a final delivery refuses an outcome naming its status and stays as it was."""
    delivery = _in(state)
    before = _fields(delivery)

    def run() -> None:
        if command == "success":
            delivery.record_success(code=200, now=NOW + timedelta(minutes=1))
        else:
            _fail(delivery, NOW + timedelta(minutes=1))

    if target is not None:
        run()
        assert str(delivery.status) == target
        assert delivery.attempt == before["attempt"] + 1
    else:
        with pytest.raises(DeliveryStatusConflictError) as refused:
            run()
        assert refused.value.code == "delivery_status_conflict"
        assert refused.value.extra == {"status": state}
        assert _fields(delivery) == before
