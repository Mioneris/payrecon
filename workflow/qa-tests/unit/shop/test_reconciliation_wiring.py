"""What the reconciliation adds to existing parts of the shop: the credit of a top-up names the run that recovered it,
and the scheduler's tasks are tasks of the worker (R13, R19 of scratchpad-reconciliation.md § Design «Домен»,
«Фоновые роли»; S1: written before the code).

Unlike test_reconciliation.py this file imports only what exists before the code, so it is in the red record:
- `TopUp.succeed(credited_via=, payment_id=, now=, run_id=None)` — `reconciliation` requires `run_id`, `webhook`
  forbids it, otherwise `TopUpCreditInvalidError` (a `ValidationFailedError`, code `top_up_credit_invalid`: a defect of
  the caller); `recovered_by_run_id` takes the run;
- `shop.presentation.tasks`: `RECONCILE_PAYMENTS`, `PURGE_INBOX`, `periodic(reconcile_every=, purge_every=)` (intervals
  as `timedelta`, from the settings) and `register_tasks(broker)` — the module is looked up first, so its absence is
  an assertion, not an import error.
"""

from __future__ import annotations

import importlib
import importlib.util
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from taskiq import InMemoryBroker

from kit.errors import ValidationFailedError
from shop.domain.money import Money
from shop.domain.top_up import CreditedVia, TopUp, TopUpStatus

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=1)
PAYMENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000f1")
RUN = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000e1")
TASKS = "shop.presentation.tasks"


def _pending() -> TopUp:
    top_up = TopUp.create(
        id=uuid.uuid4(), customer_id=uuid.uuid4(), idempotency_key="key-1", amount=Money(Decimal("25.50")), now=NOW
    )
    assert top_up.mark_pending(payment_id=PAYMENT, now=NOW) is True
    return top_up


def _state(top_up: TopUp) -> tuple[object, ...]:
    return (
        top_up.status,
        top_up.credited_via,
        top_up.credited_at,
        getattr(top_up, "recovered_by_run_id", "absent"),
        top_up.updated_at,
    )


# ---------------------------------------------------------------- R19: the credit names its run


def test_c1_pending_top_up_has_no_run():
    assert getattr(_pending(), "recovered_by_run_id", "absent") is None


def test_c2_recovered_credit_names_the_run():
    top_up = _pending()

    assert top_up.succeed(credited_via=CreditedVia.RECONCILIATION, payment_id=PAYMENT, now=LATER, run_id=RUN) is True

    assert _state(top_up) == (TopUpStatus.SUCCEEDED, CreditedVia.RECONCILIATION, LATER, RUN, LATER)


def test_c3_webhook_credit_names_no_run():
    top_up = _pending()

    assert top_up.succeed(credited_via=CreditedVia.WEBHOOK, payment_id=PAYMENT, now=LATER) is True

    assert _state(top_up) == (TopUpStatus.SUCCEEDED, CreditedVia.WEBHOOK, LATER, None, LATER)


@pytest.mark.parametrize(
    ("credited_via", "run_id"),
    [
        pytest.param(CreditedVia.RECONCILIATION, None, id="recovered_without_its_run"),
        pytest.param(CreditedVia.WEBHOOK, RUN, id="webhook_naming_a_run"),
    ],
)
def test_c4_credit_whose_run_does_not_match_its_channel_is_refused_unchanged(credited_via, run_id):
    """R19: a defect of the caller — refused before anything moves."""
    top_up = _pending()
    before = _state(top_up)

    with pytest.raises(ValidationFailedError) as refused:
        top_up.succeed(credited_via=credited_via, payment_id=PAYMENT, now=LATER, run_id=run_id)

    assert refused.value.code == "top_up_credit_invalid"
    assert type(refused.value).__name__ == "TopUpCreditInvalidError"
    assert _state(top_up) == before


# ---------------------------------------------------------------- R13: the schedule runs the worker's tasks


def _tasks_module():
    assert importlib.util.find_spec(TASKS) is not None, f"{TASKS} is not there: the shop has no background tasks"
    return importlib.import_module(TASKS)


def test_c5_every_periodic_task_is_registered_on_the_worker():
    """R13 (canon scheduling.md: names of the schedule ⊆ tasks of the worker): a scheduled name the worker does not
    know would be sent every interval and never run."""
    tasks = _tasks_module()
    broker = InMemoryBroker()
    tasks.register_tasks(broker)

    schedule = tasks.periodic(reconcile_every=timedelta(seconds=60), purge_every=timedelta(seconds=300))

    assert (tasks.RECONCILE_PAYMENTS, tasks.PURGE_INBOX) == ("shop-reconcile-payments", "shop-purge-inbox")
    assert {task.task_name: task.interval for task in schedule} == {
        "shop-reconcile-payments": timedelta(seconds=60),
        "shop-purge-inbox": timedelta(seconds=300),
    }
    registered = set(broker.get_all_tasks())
    assert {task.task_name for task in schedule} <= registered, registered


def test_c6_intervals_of_the_schedule_come_from_the_settings():
    """The schedule is a function of the settings (the stand narrows it): other intervals, the same names."""
    tasks = _tasks_module()

    schedule = tasks.periodic(reconcile_every=timedelta(seconds=3600), purge_every=timedelta(seconds=2))

    assert {task.task_name: task.interval for task in schedule} == {
        "shop-reconcile-payments": timedelta(seconds=3600),
        "shop-purge-inbox": timedelta(seconds=2),
    }
