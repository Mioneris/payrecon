"""Scheduling and cancelling a one-off action; declaring a periodic one (``every``).

Called from a consumer of an outbox event (never right after a commit in a use case — that would be a dual write:
the commit may succeed and the scheduling fail)::

    await schedule_once(expire_order, source, kind="orders-expire", key=str(order_id), run_at=expires_at,
                        order_id=str(order_id))

``kind`` + ``key`` + ``run_at`` identify the action:

- the schedule id is derived from them, so scheduling the same action again overwrites one schedule instead of
  adding a second — a redelivered event is harmless;
- the message id (``Nats-Msg-Id``) is derived from them, so a second scheduler replica cannot run it twice;
- ``cancel_schedule`` finds the schedule by the same three values.

Cancelling is reliable only until the scheduler reads the store (every second): an action may still run right after
its cancellation, so every action checks the aggregate's state before acting.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from nats.js.api import Header
from taskiq import AsyncTaskiqDecoratedTask, ScheduledTask

from kit.logging import current_correlation_id
from kit.scheduling.middleware import CORRELATION_LABEL
from kit.scheduling.source import ScheduleSource

# A schedule id becomes the last token of a key-value key ``schedule.<id>``: letters, digits, '-' and '_' only.
# A dot would split it into two tokens, and the scheduler, reading ``schedule.*``, would never see the schedule.
_SAFE = re.compile(r"[-_A-Za-z0-9]+")


def _moment(run_at: datetime) -> int:
    if run_at.tzinfo is None:
        msg = "run_at must carry its time zone"
        raise ValueError(msg)
    return int(run_at.timestamp())


@dataclass(frozen=True, slots=True)
class _ActionKeys:
    schedule_id: str
    message_id: str


def _keys(*, kind: str, key: str, run_at: datetime) -> _ActionKeys:
    """Both identities of an action, from the same three values and checked once."""
    for name, value in (("kind", kind), ("key", key)):
        if not _SAFE.fullmatch(value):
            msg = f"{name} {value!r} may contain only letters, digits, '-' and '_'"
            raise ValueError(msg)
    moment = _moment(run_at)
    return _ActionKeys(schedule_id=f"{kind}-{key}-{moment}", message_id=f"{kind}:{key}:{moment}")


def schedule_id(*, kind: str, key: str, run_at: datetime) -> str:
    return _keys(kind=kind, key=key, run_at=run_at).schedule_id


async def schedule_once(
    task: AsyncTaskiqDecoratedTask[..., Any],
    source: ScheduleSource,
    *,
    kind: str,
    key: str,
    run_at: datetime,
    **kwargs: Any,  # noqa: ANN401 - the task's own arguments
) -> str:
    """Store the action to run at ``run_at``; returns its schedule id."""
    keys = _keys(kind=kind, key=key, run_at=run_at)
    labels: dict[str, str] = {Header.MSG_ID: keys.message_id}
    correlation_id = current_correlation_id()
    if correlation_id:
        labels[CORRELATION_LABEL] = correlation_id
    await (
        task.kicker()
        .with_schedule_id(keys.schedule_id)
        .with_labels(**labels)
        .schedule_by_time(source, run_at, **kwargs)
    )
    return keys.schedule_id


async def cancel_schedule(source: ScheduleSource, *, kind: str, key: str, run_at: datetime) -> None:
    await source.delete_schedule(schedule_id(kind=kind, key=key, run_at=run_at))


def every(task_name: str, *, interval: timedelta) -> ScheduledTask:
    """A periodic action for ``serve_scheduler(periodic=...)``: the task runs again every ``interval``."""
    return ScheduledTask(task_name=task_name, labels={}, args=[], kwargs={}, schedule_id=task_name, interval=interval)
