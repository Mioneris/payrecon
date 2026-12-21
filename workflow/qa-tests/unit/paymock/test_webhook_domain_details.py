"""Details of the fault rule and delivery aggregates the S1 suites left open (scratchpad-paymock-webhooks § Design
«Домен»; S3 code pass): what a refusal names, when a change stamps `updated_at`, a code kept only for an HTTP failure,
a lease refused to a final delivery.

S3: written after the code, killing the survivors of `make mutate` over `paymock/domain/{faults,deliveries}.py`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from paymock.domain.deliveries import DeliveryFailure, DeliveryStatus, RetrySchedule, WebhookDelivery
from paymock.domain.errors import DeliveryStatusConflictError, FaultRuleExhaustedError
from paymock.domain.faults import FaultMode, FaultRule

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(seconds=7)


def _rule(mode: FaultMode = FaultMode.DROP, remaining: int | None = None) -> FaultRule:
    return FaultRule.create(
        rule_id=uuid.uuid4(), mode=mode, delay_s=None, remaining=remaining, event_type=None, payment_id=None, now=NOW
    )


def _planned(rule: FaultRule | None = None) -> WebhookDelivery:
    return WebhookDelivery.plan(delivery_id=uuid.uuid4(), event_id=uuid.uuid4(), rule=rule, now=NOW)


# ---------------------------------------------------------------- fault rule


def test_c1_spending_an_exhausted_rule_names_the_rule():
    rule = _rule(remaining=1)
    rule.consume()

    with pytest.raises(FaultRuleExhaustedError) as refused:
        rule.consume()

    assert refused.value.code == "fault_rule_exhausted"
    assert refused.value.extra == {"rule_id": str(rule.id)}


def test_c2_delete_stamps_the_change():
    rule = _rule()

    rule.delete(LATER)

    assert (rule.deleted_at, rule.updated_at, rule.created_at) == (LATER, LATER, NOW)


# ---------------------------------------------------------------- delivery


def test_c3_success_stamps_the_change():
    delivery = _planned()

    delivery.record_success(code=200, now=LATER)

    assert (delivery.updated_at, delivery.created_at) == (LATER, NOW)


@pytest.mark.parametrize(
    ("delays_s", "status"),
    [pytest.param((1,), "scheduled", id="retry_left"), pytest.param((), "failed", id="last_attempt")],
)
def test_c4_failure_stamps_the_change(delays_s, status):
    delivery = _planned()

    delivery.record_failure(
        failure=DeliveryFailure.HTTP_STATUS, code=503, now=LATER, schedule=RetrySchedule(delays_s=delays_s)
    )

    assert (str(delivery.status), delivery.updated_at, delivery.created_at) == (status, LATER, NOW)


@pytest.mark.parametrize("failure", [DeliveryFailure.TIMEOUT, DeliveryFailure.CONNECTION_ERROR])
def test_c5_code_given_with_a_failure_without_a_response_is_not_kept(failure):
    """`response_code` describes an HTTP answer: an attempt that got none keeps no code, whatever the caller passed."""
    delivery = _planned()

    delivery.record_failure(failure=failure, code=504, now=LATER, schedule=RetrySchedule())

    assert (delivery.response_code, delivery.last_failure) == (None, failure)


@pytest.mark.parametrize("status", ["delivered", "failed", "dropped"])
def test_c6_final_delivery_is_not_leased_and_the_refusal_names_its_status(status):
    if status == "dropped":
        delivery = _planned(_rule(FaultMode.DROP))
    else:
        delivery = _planned()
        if status == "delivered":
            delivery.record_success(code=200, now=NOW)
        else:
            delivery.record_failure(
                failure=DeliveryFailure.HTTP_STATUS, code=503, now=NOW, schedule=RetrySchedule(delays_s=())
            )
    assert delivery.status is DeliveryStatus(status)
    before = delivery.next_attempt_at

    with pytest.raises(DeliveryStatusConflictError) as refused:
        delivery.claim(lease_until=LATER)

    assert refused.value.code == "delivery_status_conflict"
    assert refused.value.extra == {"status": status}
    assert (str(delivery.status), delivery.next_attempt_at) == (status, before)
