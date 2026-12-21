"""Fault rule aggregate of paymock (W18 of scratchpad-paymock-webhooks § Design «Домен»): the invariants of a rule,
which events it matches, which of several rules applies, spending and deleting it.

Rules by event type alone are proven here and not on the shared stand (W6): such a rule would match the events of
every parallel test. S1: written before `paymock.domain.faults` exists, so this file is not in the red record (a
missing module is a collection error, not a red); `make mutate` over `paymock/domain/faults.py` proves it can fail.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from paymock.domain.faults import MAX_DELAY_S, MAX_REMAINING, FaultMode, FaultRule, pick

from kit.errors import RuleViolationError
from paymock.domain.errors import FaultRuleExhaustedError, FaultRuleInvalidError, FaultRuleNotFoundError
from paymock.domain.events import EventType

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
SUCCEEDED = EventType.PAYMENT_SUCCEEDED
EXPIRED = EventType.PAYMENT_EXPIRED


def _rule(**overrides: Any) -> FaultRule:
    arguments: dict[str, Any] = {
        "rule_id": uuid.uuid4(),
        "mode": FaultMode.DROP,
        "delay_s": None,
        "remaining": None,
        "event_type": None,
        "payment_id": None,
        "now": NOW,
    } | overrides
    return FaultRule.create(**arguments)


# ---------------------------------------------------------------- create: the invariants


def test_c1_created_rule_holds_what_it_was_given():
    rule_id, payment_id = uuid.uuid4(), uuid.uuid4()

    rule = _rule(rule_id=rule_id, mode=FaultMode.DELAY, delay_s=30, remaining=3, event_type=SUCCEEDED,
                 payment_id=payment_id)

    assert rule.id == rule_id
    assert (str(rule.mode), rule.delay_s, rule.remaining, rule.event_type, rule.payment_id) == (
        "delay", 30, 3, SUCCEEDED, payment_id,
    )
    assert (rule.created_at, rule.updated_at, rule.deleted_at) == (NOW, NOW, None)
    assert rule.exhausted is False


def test_c2_modes_and_bounds_are_the_designed_ones():
    assert {str(mode) for mode in FaultMode} == {"deliver", "drop", "delay"}
    assert (MAX_DELAY_S, MAX_REMAINING) == (3600, 1000)


@pytest.mark.parametrize(
    ("mode", "delay_s", "remaining", "field"),
    [
        pytest.param(FaultMode.DELAY, None, None, "delay_s", id="delay_without_delay_s"),
        pytest.param(FaultMode.DROP, 5, None, "delay_s", id="drop_with_delay_s"),
        pytest.param(FaultMode.DELIVER, 5, None, "delay_s", id="deliver_with_delay_s"),
        pytest.param(FaultMode.DELAY, 0, None, "delay_s", id="delay_s_0"),
        pytest.param(FaultMode.DELAY, -1, None, "delay_s", id="delay_s_negative"),
        pytest.param(FaultMode.DELAY, 3601, None, "delay_s", id="delay_s_3601"),
        pytest.param(FaultMode.DROP, None, 0, "remaining", id="remaining_0"),
        pytest.param(FaultMode.DROP, None, -1, "remaining", id="remaining_negative"),
        pytest.param(FaultMode.DROP, None, 1001, "remaining", id="remaining_1001"),
    ],
)
def test_c3_invalid_rule_is_refused_naming_the_field(mode, delay_s, remaining, field):
    with pytest.raises(FaultRuleInvalidError) as refused:
        _rule(mode=mode, delay_s=delay_s, remaining=remaining)

    assert refused.value.code == "fault_rule_invalid"
    assert isinstance(refused.value, RuleViolationError)
    assert refused.value.extra == {"field": field}


@pytest.mark.parametrize(
    ("mode", "delay_s", "remaining"),
    [
        pytest.param(FaultMode.DELAY, 1, 1, id="lower_bounds"),
        pytest.param(FaultMode.DELAY, 3600, 1000, id="upper_bounds"),
        pytest.param(FaultMode.DROP, None, None, id="drop_unlimited"),
        pytest.param(FaultMode.DELIVER, None, 1, id="deliver_once"),
    ],
)
def test_c4_rule_inside_the_bounds_is_created(mode, delay_s, remaining):
    rule = _rule(mode=mode, delay_s=delay_s, remaining=remaining)

    assert (rule.mode, rule.delay_s, rule.remaining) == (mode, delay_s, remaining)


# ---------------------------------------------------------------- matches


@pytest.mark.parametrize(
    ("event_type", "on_payment", "event", "of_payment", "expected"),
    [
        pytest.param(None, False, SUCCEEDED, "mine", True, id="any_matches_any"),
        pytest.param(None, False, EXPIRED, "other", True, id="any_matches_other_payment"),
        pytest.param(SUCCEEDED, False, SUCCEEDED, "other", True, id="type_matches_its_type"),
        pytest.param(SUCCEEDED, False, EXPIRED, "mine", False, id="type_misses_other_type"),
        pytest.param(None, True, EXPIRED, "mine", True, id="payment_matches_its_payment"),
        pytest.param(None, True, SUCCEEDED, "other", False, id="payment_misses_other_payment"),
        pytest.param(SUCCEEDED, True, SUCCEEDED, "mine", True, id="both_match"),
        pytest.param(SUCCEEDED, True, EXPIRED, "mine", False, id="both_type_misses"),
        pytest.param(SUCCEEDED, True, SUCCEEDED, "other", False, id="both_payment_misses"),
    ],
)
def test_c5_rule_matches_by_its_set_fields_only(event_type, on_payment, event, of_payment, expected):
    """A field left null matches anything, a set field matches only its value."""
    mine, other = uuid.uuid4(), uuid.uuid4()
    rule = _rule(event_type=event_type, payment_id=mine if on_payment else None)

    assert rule.matches(event, mine if of_payment == "mine" else other) is expected


def test_c6_exhausted_rule_matches_nothing():
    payment_id = uuid.uuid4()
    rule = _rule(remaining=1, payment_id=payment_id)
    rule.consume()

    assert rule.exhausted is True
    assert rule.matches(SUCCEEDED, payment_id) is False


def test_c7_deleted_rule_matches_nothing():
    payment_id = uuid.uuid4()
    rule = _rule(payment_id=payment_id)
    rule.delete(NOW + timedelta(minutes=1))

    assert rule.matches(SUCCEEDED, payment_id) is False


# ---------------------------------------------------------------- specificity and pick


def test_c8_specificity_ranks_payment_above_type():
    payment_id = uuid.uuid4()

    ranks = [
        _rule(payment_id=payment_id, event_type=SUCCEEDED).specificity,
        _rule(payment_id=payment_id).specificity,
        _rule(event_type=SUCCEEDED).specificity,
        _rule().specificity,
    ]

    assert ranks == [(1, 1), (1, 0), (0, 1), (0, 0)]
    assert ranks == sorted(ranks, reverse=True)


def test_c9_pick_prefers_specific_then_older_then_lower_id():
    payment_id = uuid.uuid4()
    low, high = sorted([uuid.uuid4(), uuid.uuid4()])
    any_old = _rule(now=NOW - timedelta(hours=1))
    by_type = _rule(event_type=SUCCEEDED, now=NOW)
    by_payment_new = _rule(payment_id=payment_id, now=NOW + timedelta(minutes=2))
    by_payment_old_high = _rule(rule_id=high, payment_id=payment_id, now=NOW + timedelta(minutes=1))
    by_payment_old_low = _rule(rule_id=low, payment_id=payment_id, now=NOW + timedelta(minutes=1))

    assert pick([any_old, by_type]) is by_type
    assert pick([by_type, by_payment_new]) is by_payment_new
    assert pick([by_payment_new, by_payment_old_high, any_old]) is by_payment_old_high
    assert pick([by_payment_old_high, by_payment_new, by_payment_old_low]) is by_payment_old_low
    assert pick([by_payment_old_low, by_payment_old_high]) is by_payment_old_low
    assert pick([any_old]) is any_old
    assert pick([]) is None


def test_c10_pick_among_equally_specific_takes_the_oldest():
    rules = [_rule(event_type=EXPIRED, now=NOW + timedelta(seconds=offset)) for offset in (5, 1, 3)]

    assert pick(rules) is rules[1]


# ---------------------------------------------------------------- consume


def test_c11_consume_spends_one_and_ends_at_zero():
    rule = _rule(remaining=2)

    rule.consume()
    assert (rule.remaining, rule.exhausted) == (1, False)
    rule.consume()
    assert (rule.remaining, rule.exhausted) == (0, True)


def test_c12_rule_without_remaining_is_never_spent():
    rule = _rule(remaining=None)

    for _ in range(MAX_REMAINING + 1):
        rule.consume()

    assert (rule.remaining, rule.exhausted) == (None, False)


def test_c13_consuming_an_exhausted_rule_is_a_defect():
    rule = _rule(remaining=1)
    rule.consume()

    with pytest.raises(FaultRuleExhaustedError):
        rule.consume()

    assert rule.remaining == 0


# ---------------------------------------------------------------- delete


def test_c14_delete_is_soft_and_a_second_delete_is_not_found():
    rule = _rule(remaining=3)
    later = NOW + timedelta(minutes=5)

    rule.delete(later)

    assert rule.deleted_at == later
    assert rule.remaining == 3
    with pytest.raises(FaultRuleNotFoundError) as refused:
        rule.delete(later + timedelta(minutes=1))
    assert refused.value.code == "fault_rule_not_found"
    assert str(refused.value.extra["rule_id"]) == str(rule.id)
    assert rule.deleted_at == later
