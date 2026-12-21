"""Webhook delivery: one attempt series of sending one event to the merchant (D-0024).

A delivery is planned in the transaction of its event, with the fault rule that applies, or created by hand from the
panel (D-0026, past the rules). ``next_attempt_at`` is the queue: the dispatcher takes due ``scheduled`` rows, the
worker sends and records the outcome. A failed attempt is an outcome, not an error: the delivery waits for the next
attempt by the schedule, and after the last one it is ``failed``.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, Self

from kit.domain import AggregateRoot
from paymock.domain.errors import DeliveryStatusConflictError
from paymock.domain.faults import FaultMode, FaultRule

DEFAULT_RETRY_DELAYS_S: Final = (10, 60, 300, 1800)
"""Pauses after attempts 1..4: five attempts over about 36 minutes (B8, an assumption not checked with a source)."""


class DeliveryStatus(StrEnum):
    SCHEDULED = "scheduled"
    DELIVERED = "delivered"
    FAILED = "failed"
    DROPPED = "dropped"


class DeliveryTrigger(StrEnum):
    AUTO = "auto"
    MANUAL = "manual"


class DeliveryFailure(StrEnum):
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    HTTP_STATUS = "http_status"


TRANSITIONS: Mapping[DeliveryStatus, frozenset[DeliveryStatus]] = {
    DeliveryStatus.SCHEDULED: frozenset({DeliveryStatus.SCHEDULED, DeliveryStatus.DELIVERED, DeliveryStatus.FAILED}),
}
"""Every allowed move by an attempt's outcome; a status absent from the keys is final. ``dropped`` is planned so."""


@dataclass(frozen=True, kw_only=True)
class RetrySchedule:
    """Pauses between attempts; one attempt more than pauses."""

    delays_s: tuple[int, ...] = DEFAULT_RETRY_DELAYS_S

    @property
    def max_attempts(self) -> int:
        return len(self.delays_s) + 1

    def next_after(self, attempt: int) -> int | None:
        """Pause after attempt number ``attempt`` (1-based); ``None`` when it was the last one."""
        if 1 <= attempt <= len(self.delays_s):
            return self.delays_s[attempt - 1]
        return None


@dataclass(kw_only=True)
class WebhookDelivery(AggregateRoot[uuid.UUID]):
    """Sending one event. ``attempt`` counts attempts made; ``response_code`` and ``last_failure`` describe the last.

    Records no events: the panel reads deliveries from the table, nothing reacts to them.
    """

    event_id: uuid.UUID
    trigger: DeliveryTrigger
    fault: FaultMode | None
    fault_rule_id: uuid.UUID | None
    status: DeliveryStatus
    attempt: int
    response_code: int | None
    last_failure: DeliveryFailure | None
    next_attempt_at: datetime | None
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def _new(
        cls,
        *,
        delivery_id: uuid.UUID,
        event_id: uuid.UUID,
        trigger: DeliveryTrigger,
        rule: FaultRule | None,
        now: datetime,
    ) -> Self:
        status, due = DeliveryStatus.SCHEDULED, now
        if rule is not None and rule.mode is FaultMode.DROP:
            status, due = DeliveryStatus.DROPPED, None
        elif rule is not None and rule.mode is FaultMode.DELAY and rule.delay_s is not None:
            due = now + timedelta(seconds=rule.delay_s)
        return cls(
            id=delivery_id,
            event_id=event_id,
            trigger=trigger,
            fault=None if rule is None else rule.mode,
            fault_rule_id=None if rule is None else rule.id,
            status=status,
            attempt=0,
            response_code=None,
            last_failure=None,
            next_attempt_at=due,
            delivered_at=None,
            created_at=now,
            updated_at=now,
        )

    @classmethod
    def plan(cls, *, delivery_id: uuid.UUID, event_id: uuid.UUID, rule: FaultRule | None, now: datetime) -> Self:
        """Delivery of a new event: due now, later by ``delay``, or ``dropped`` without attempts by ``drop``."""
        return cls._new(delivery_id=delivery_id, event_id=event_id, trigger=DeliveryTrigger.AUTO, rule=rule, now=now)

    @classmethod
    def manual(cls, *, delivery_id: uuid.UUID, event_id: uuid.UUID, now: datetime) -> Self:
        """Delivery asked from the panel: due now, past the rules (D-0026)."""
        return cls._new(delivery_id=delivery_id, event_id=event_id, trigger=DeliveryTrigger.MANUAL, rule=None, now=now)

    def claim(self, *, lease_until: datetime) -> None:
        """Lease the next attempt: the row is not due again until the lease ends (the dispatcher does it in SQL)."""
        self._require_scheduled()
        self.next_attempt_at = lease_until

    def record_success(self, *, code: int, now: datetime) -> None:
        self._move(DeliveryStatus.DELIVERED)
        self.attempt += 1
        self.response_code = code
        self.last_failure = None
        self.delivered_at = now
        self.next_attempt_at = None
        self.updated_at = now

    def record_failure(
        self, *, failure: DeliveryFailure, code: int | None, now: datetime, schedule: RetrySchedule
    ) -> None:
        """A failed attempt: wait for the next one by the schedule, or fail after the last."""
        pause = schedule.next_after(self.attempt + 1)
        self._move(DeliveryStatus.FAILED if pause is None else DeliveryStatus.SCHEDULED)
        self.attempt += 1
        self.response_code = code if failure is DeliveryFailure.HTTP_STATUS else None
        self.last_failure = failure
        self.next_attempt_at = None if pause is None else now + timedelta(seconds=pause)
        self.updated_at = now

    def _require_scheduled(self) -> None:
        if self.status is not DeliveryStatus.SCHEDULED:
            raise DeliveryStatusConflictError(extra={"status": self.status.value})

    def _move(self, target: DeliveryStatus) -> None:
        if target not in TRANSITIONS.get(self.status, frozenset()):
            raise DeliveryStatusConflictError(extra={"status": self.status.value})
        self.status = target
