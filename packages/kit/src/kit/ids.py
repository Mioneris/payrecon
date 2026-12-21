"""Identifier and time ports with their production implementations.

Domain code receives ids and the current time from these ports instead of calling ``uuid``/``datetime``
directly: tests substitute fixed values and the domain stays deterministic.
"""

import uuid
from datetime import UTC, datetime
from typing import Protocol


class IdGenerator(Protocol):
    def new_id(self) -> uuid.UUID: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


class UUIDv7Generator:
    """Time-ordered ids: known before flush, not enumerable, append-friendly for btree indexes."""

    def new_id(self) -> uuid.UUID:
        return uuid.uuid7()


class SystemClock:
    """Timezone-aware UTC clock. Naive datetimes never enter the system."""

    def now(self) -> datetime:
        return datetime.now(UTC)
