"""The run of a reconciliation in the shop domain: its start, its one final move, the lease, the cut-off of fresh
events (R11, R19 of scratchpad-reconciliation.md § Design «Домен»; D-0034).

Interface the tests call (§ Design «Домен», with the parameter names S1 fixed in the Decisions Log): every call goes by
keyword, so the order of parameters is the implementation's.
- `ReconciliationRun.start(id=, trigger=, cursor_from=, now=)` → `running`, `fetched = recovered = 0`, no end;
- `is_stale(now=, lease=) -> bool` — `running` and `started_at <= now - lease`;
- `abandon(now=) -> bool`, `succeed(cursor_to=, fetched=, recovered=, now=) -> bool`,
  `fail(failure=, fetched=, recovered=, now=) -> bool` — only from `running`, otherwise `False` and nothing moves;
- `fresh_cutoff(trigger=, now=, grace=) -> datetime | None`.

S1: written before `shop.domain.reconciliation` exists, so this file is not in the red record (a missing module is a
collection error, not a red); `make mutate` over `shop/domain/reconciliation.py` proves it can fail (S3).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from shop.domain.reconciliation import (
    ReconciliationAction,
    ReconciliationFailure,
    ReconciliationRun,
    ReconciliationStatus,
    ReconciliationTrigger,
    fresh_cutoff,
)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(seconds=30)
LEASE = timedelta(seconds=300)
RUN_ID = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000e1")
FINAL = [ReconciliationStatus.SUCCEEDED, ReconciliationStatus.FAILED, ReconciliationStatus.ABANDONED]


def _running(
    *, cursor_from: int = 40, trigger: ReconciliationTrigger = ReconciliationTrigger.MANUAL
) -> ReconciliationRun:
    return ReconciliationRun.start(id=RUN_ID, trigger=trigger, cursor_from=cursor_from, now=NOW)


def _in(status: ReconciliationStatus) -> ReconciliationRun:
    """A run brought to `status` through its own moves."""
    run = _running()
    if status is ReconciliationStatus.SUCCEEDED:
        assert run.succeed(cursor_to=60, fetched=20, recovered=2, now=LATER) is True
    elif status is ReconciliationStatus.FAILED:
        assert run.fail(failure=ReconciliationFailure.OPERATOR_UNAVAILABLE, fetched=5, recovered=1, now=LATER) is True
    elif status is ReconciliationStatus.ABANDONED:
        assert run.abandon(now=LATER) is True
    return run


def _state(run: ReconciliationRun) -> dict[str, object]:
    return {
        name: getattr(run, name)
        for name in (
            "id",
            "trigger",
            "status",
            "cursor_from",
            "cursor_to",
            "fetched",
            "recovered",
            "failure",
            "started_at",
            "finished_at",
        )
    }


# ---------------------------------------------------------------- the sets the store and the API keep


def test_c1_values_of_the_sets_are_the_stored_ones():
    """R19: the values are what the columns, their CHECKs and the panel carry."""
    assert {item.value for item in ReconciliationTrigger} == {"schedule", "manual"}
    assert {item.value for item in ReconciliationStatus} == {"running", "succeeded", "failed", "abandoned"}
    assert {item.value for item in ReconciliationAction} == {
        "recovered",
        "marked_failed",
        "marked_expired",
        "already_applied",
        "unknown_payment",
    }
    assert {item.value for item in ReconciliationFailure} == {
        "operator_unavailable",
        "operator_rejected",
        "feed_behind_cursor",
        "event_failed",
    }


# ---------------------------------------------------------------- R19: the start


@pytest.mark.parametrize("trigger", list(ReconciliationTrigger), ids=lambda trigger: trigger.value)
def test_c2_run_starts_running_from_the_cursor_with_nothing_counted(trigger):
    run = _running(cursor_from=40, trigger=trigger)

    assert _state(run) == {
        "id": RUN_ID,
        "trigger": trigger,
        "status": ReconciliationStatus.RUNNING,
        "cursor_from": 40,
        "cursor_to": None,
        "fetched": 0,
        "recovered": 0,
        "failure": None,
        "started_at": NOW,
        "finished_at": None,
    }


# ---------------------------------------------------------------- R19: the one final move


def test_c3_succeed_ends_the_run_at_its_cursor():
    run = _running()

    assert run.succeed(cursor_to=60, fetched=20, recovered=2, now=LATER) is True

    assert (run.status, run.cursor_to, run.fetched, run.recovered, run.failure, run.finished_at) == (
        ReconciliationStatus.SUCCEEDED,
        60,
        20,
        2,
        None,
        LATER,
    )
    assert (run.cursor_from, run.started_at) == (40, NOW)


@pytest.mark.parametrize("failure", list(ReconciliationFailure), ids=lambda failure: failure.value)
def test_c4_fail_ends_the_run_with_its_failure_and_no_end_of_feed(failure):
    run = _running()

    assert run.fail(failure=failure, fetched=7, recovered=3, now=LATER) is True

    assert (run.status, run.failure, run.cursor_to, run.fetched, run.recovered, run.finished_at) == (
        ReconciliationStatus.FAILED,
        failure,
        None,
        7,
        3,
        LATER,
    )


def test_c5_abandon_ends_the_run_without_a_result():
    run = _running()

    assert run.abandon(now=LATER) is True

    assert (run.status, run.cursor_to, run.failure, run.fetched, run.recovered, run.finished_at) == (
        ReconciliationStatus.ABANDONED,
        None,
        None,
        0,
        0,
        LATER,
    )


MOVES = {
    "succeed": lambda run: run.succeed(cursor_to=99, fetched=50, recovered=9, now=LATER + timedelta(minutes=1)),
    "fail": lambda run: run.fail(
        failure=ReconciliationFailure.EVENT_FAILED, fetched=50, recovered=9, now=LATER + timedelta(minutes=1)
    ),
    "abandon": lambda run: run.abandon(now=LATER + timedelta(minutes=1)),
}


@pytest.mark.parametrize("move", list(MOVES))
@pytest.mark.parametrize("status", FINAL, ids=lambda status: status.value)
def test_c6_final_run_never_moves_again(status, move):
    """R19: a result is written only to a live run — a run abandoned meanwhile keeps its end (the finish of a run that
    outlived its lease is a no-op)."""
    run = _in(status)
    before = _state(run)

    assert MOVES[move](run) is False

    assert _state(run) == before


# ---------------------------------------------------------------- R19: the lease


@pytest.mark.parametrize(
    ("age", "stale"),
    [
        pytest.param(LEASE, True, id="exactly_the_lease"),
        pytest.param(LEASE + timedelta(seconds=1), True, id="past_the_lease"),
        pytest.param(LEASE - timedelta(microseconds=1), False, id="a_microsecond_short"),
        pytest.param(timedelta(0), False, id="just_started"),
    ],
)
def test_c7_running_run_is_stale_from_the_end_of_its_lease(age, stale):
    run = _running()

    assert run.is_stale(now=NOW + age, lease=LEASE) is stale


@pytest.mark.parametrize("status", FINAL, ids=lambda status: status.value)
def test_c8_final_run_is_never_stale(status):
    assert _in(status).is_stale(now=NOW + LEASE * 10, lease=LEASE) is False


# ---------------------------------------------------------------- R11: fresh events (D-0034)


def test_c9_schedule_leaves_the_freshest_events_to_their_webhook():
    """R11: the schedule stops at events newer than `now - grace` — their webhook may still be on its way."""
    assert fresh_cutoff(
        trigger=ReconciliationTrigger.SCHEDULE, now=NOW, grace=timedelta(seconds=10)
    ) == NOW - timedelta(seconds=10)


def test_c10_manual_run_reads_every_event():
    """R11 (D-0034): the manual run has no window — it reads the feed to its end."""
    assert fresh_cutoff(trigger=ReconciliationTrigger.MANUAL, now=NOW, grace=timedelta(seconds=10)) is None
