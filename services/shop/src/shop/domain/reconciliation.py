"""Reconciliation: the shop reads the operator's feed itself and settles what its webhooks missed (R3, R4; D-0034).

A run reads the feed from the cursor (a position in the feed, D-0017/D-0018) and settles every event by the same step
as the webhook (I4). One run is live at a time; a run whose process died keeps the store busy only for its lease.
A run ends once: ``succeeded`` moves the cursor to its ``cursor_to``, ``failed`` leaves the cursor where it was, and
``abandoned`` is the end another start gives a run that outlived its lease. A finish that comes after that is a
no-op, so the result of a run is written only while it is live.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Self


class ReconciliationTrigger(StrEnum):
    SCHEDULE = "schedule"
    MANUAL = "manual"


class ReconciliationStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    ABANDONED = "abandoned"


class ReconciliationAction(StrEnum):
    """What the run did with one event of the feed."""

    RECOVERED = "recovered"
    MARKED_FAILED = "marked_failed"
    MARKED_EXPIRED = "marked_expired"
    ALREADY_APPLIED = "already_applied"
    UNKNOWN_PAYMENT = "unknown_payment"


class ReconciliationFailure(StrEnum):
    """Why a run ended ``failed``: the cursor stays, the next run reads the same stretch again (I2)."""

    OPERATOR_UNAVAILABLE = "operator_unavailable"
    OPERATOR_REJECTED = "operator_rejected"
    FEED_BEHIND_CURSOR = "feed_behind_cursor"
    EVENT_FAILED = "event_failed"


def fresh_cutoff(*, trigger: ReconciliationTrigger, now: datetime, grace: timedelta) -> datetime | None:
    """The newest event a run settles, or ``None`` for the whole feed.

    The schedule leaves events younger than ``grace`` to their webhook, which may still be on its way; the manual run
    reads the feed to its end (D-0034).
    """
    if trigger is ReconciliationTrigger.SCHEDULE:
        return now - grace
    return None


@dataclass(kw_only=True)
class ReconciliationRun:
    """One reading of the feed, from ``cursor_from``; moves answer whether they moved, like ``TopUp``.

    ``cursor_to`` is set by ``succeed`` only, ``failure`` by ``fail`` only; ``fetched`` counts events read,
    ``recovered`` those whose money the run itself credited.
    """

    id: uuid.UUID
    trigger: ReconciliationTrigger
    status: ReconciliationStatus
    cursor_from: int
    cursor_to: int | None
    fetched: int
    recovered: int
    failure: ReconciliationFailure | None
    started_at: datetime
    finished_at: datetime | None

    @classmethod
    def start(
        cls,
        *,
        id: uuid.UUID,  # noqa: A002 - the entity's own field name
        trigger: ReconciliationTrigger,
        cursor_from: int,
        now: datetime,
    ) -> Self:
        return cls(
            id=id,
            trigger=trigger,
            status=ReconciliationStatus.RUNNING,
            cursor_from=cursor_from,
            cursor_to=None,
            fetched=0,
            recovered=0,
            failure=None,
            started_at=now,
            finished_at=None,
        )

    @property
    def is_running(self) -> bool:
        return self.status is ReconciliationStatus.RUNNING

    def is_stale(self, *, now: datetime, lease: timedelta) -> bool:
        """A live run whose lease is over: its process is taken for dead, and a new start may abandon it."""
        return self.is_running and self.started_at <= now - lease

    def abandon(self, *, now: datetime) -> bool:
        if not self.is_running:
            return False
        self._finish(ReconciliationStatus.ABANDONED, now)
        return True

    def succeed(self, *, cursor_to: int, fetched: int, recovered: int, now: datetime) -> bool:
        if not self.is_running:
            return False
        self.cursor_to = cursor_to
        self._count(fetched, recovered)
        self._finish(ReconciliationStatus.SUCCEEDED, now)
        return True

    def fail(self, *, failure: ReconciliationFailure, fetched: int, recovered: int, now: datetime) -> bool:
        if not self.is_running:
            return False
        self.failure = failure
        self._count(fetched, recovered)
        self._finish(ReconciliationStatus.FAILED, now)
        return True

    def _count(self, fetched: int, recovered: int) -> None:
        self.fetched = fetched
        self.recovered = recovered

    def _finish(self, target: ReconciliationStatus, now: datetime) -> None:
        self.status = target
        self.finished_at = now
