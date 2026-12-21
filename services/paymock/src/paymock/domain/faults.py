"""Fault rule: a failure of webhook delivery ordered from the panel (deliver, drop or delay).

A rule selects events by type and/or payment; a field left empty matches anything. Of several matching rules the
most specific applies (payment above type), then the oldest, then the lowest id — one deterministic choice. Applying
a rule spends one of its ``remaining`` uses (``None`` — unlimited); a spent rule stays in history and matches nothing.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final, Self

from kit.domain import AggregateRoot
from paymock.domain.errors import FaultRuleExhaustedError, FaultRuleInvalidError, FaultRuleNotFoundError
from paymock.domain.events import EventType

MAX_DELAY_S: Final = 3600
MAX_REMAINING: Final = 1000


class FaultMode(StrEnum):
    DELIVER = "deliver"
    DROP = "drop"
    DELAY = "delay"


def _require_within(field: str, value: int | None, upper: int) -> None:
    if value is not None and not 1 <= value <= upper:
        raise FaultRuleInvalidError(extra={"field": field})


@dataclass(kw_only=True)
class FaultRule(AggregateRoot[uuid.UUID]):
    """A rule of the panel. Records no events: it is applied inside the transaction of the event it matches."""

    mode: FaultMode
    delay_s: int | None
    remaining: int | None
    event_type: EventType | None
    payment_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    @classmethod
    def create(  # noqa: PLR0913 - every field a new rule starts with, all keyword-only
        cls,
        *,
        rule_id: uuid.UUID,
        mode: FaultMode,
        delay_s: int | None,
        remaining: int | None,
        event_type: EventType | None,
        payment_id: uuid.UUID | None,
        now: datetime,
    ) -> Self:
        """A new rule. ``delay_s`` is set exactly for ``delay``; both numbers stay within their bounds."""
        if (mode is FaultMode.DELAY) != (delay_s is not None):
            raise FaultRuleInvalidError(extra={"field": "delay_s"})
        _require_within("delay_s", delay_s, MAX_DELAY_S)
        _require_within("remaining", remaining, MAX_REMAINING)
        return cls(
            id=rule_id,
            mode=mode,
            delay_s=delay_s,
            remaining=remaining,
            event_type=event_type,
            payment_id=payment_id,
            created_at=now,
            updated_at=now,
            deleted_at=None,
        )

    @property
    def exhausted(self) -> bool:
        return self.remaining == 0

    @property
    def specificity(self) -> tuple[int, int]:
        """Rank of the rule among matching ones: a payment counts above a type."""
        return (int(self.payment_id is not None), int(self.event_type is not None))

    def matches(self, event_type: EventType, payment_id: uuid.UUID) -> bool:
        if self.deleted_at is not None or self.exhausted:
            return False
        return (self.event_type is None or self.event_type is event_type) and (
            self.payment_id is None or self.payment_id == payment_id
        )

    def consume(self) -> None:
        """Spend one use. An unlimited rule is not changed; an exhausted one is never chosen, so it is a defect.

        ``updated_at`` stays: it marks changes made from the panel, spending is visible in ``remaining`` itself.
        """
        if self.exhausted:
            raise FaultRuleExhaustedError(extra={"rule_id": str(self.id)})
        if self.remaining is not None:
            self.remaining -= 1

    def delete(self, now: datetime) -> None:
        """Soft delete: the rule stops applying and leaves the list, its history stays."""
        if self.deleted_at is not None:
            raise FaultRuleNotFoundError(extra={"rule_id": str(self.id)})
        self.deleted_at = now
        self.updated_at = now


def pick(rules: Iterable[FaultRule]) -> FaultRule | None:
    """The rule that applies: most specific, then the oldest, then the lowest id. ``None`` when there is none."""
    return min(
        rules,
        key=lambda rule: (-rule.specificity[0], -rule.specificity[1], rule.created_at, rule.id),
        default=None,
    )
