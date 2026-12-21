"""Building blocks of a service domain model: entity, aggregate root, domain event.

Pure Python without dependencies. Services keep their own entities, value objects and enums; only these
bases are shared, so the outbox in the kit can accept any service's events without knowing their types.
"""

import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime


@dataclass(kw_only=True)
class Entity[ID]:
    """Object with identity. Compare entities by ``id`` explicitly: dataclass equality compares all fields."""

    id: ID


@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    """Fact that already happened inside one aggregate.

    ``occurred_at`` has no default: the aggregate takes it from the ``Clock`` port, so tests stay deterministic.
    ``event_id`` doubles as the NATS message id and the inbox key, which makes delivery idempotent.
    ``version`` is the aggregate's version after this event, stamped when the aggregate records it (0 — never
    recorded): consumers run in parallel and see an aggregate's events in any order, so one that cares about order
    keeps the last version it applied and drops anything not newer.
    Subclasses carry identifiers only — no personal data travels in events.
    """

    occurred_at: datetime
    event_id: uuid.UUID = field(default_factory=uuid.uuid7)
    version: int = 0


@dataclass(kw_only=True)
class AggregateRoot[ID](Entity[ID]):
    """Consistency boundary. State changes only through its methods, which record events as they go.

    ``version`` counts the events the aggregate has recorded over its life; the repository stores it and loads it
    back, so numbering goes on across units of work. Like the events, it is bookkeeping and stays out of equality.
    """

    version: int = field(default=0, compare=False)
    _events: list[DomainEvent] = field(default_factory=list[DomainEvent], init=False, repr=False, compare=False)

    def _record(self, event: DomainEvent) -> None:
        self.version += 1
        self._events.append(replace(event, version=self.version))

    def pull_events(self) -> list[DomainEvent]:
        """Hand recorded events over to the outbox and forget them, so they are written exactly once."""
        events, self._events = self._events, []
        return events
