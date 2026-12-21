"""Event outbox port.

A use case hands the aggregate's events to the outbox inside its unit of work, right after saving the aggregate::

    async with self.uow:
        await self.orders.save(order)
        await self.outbox.add(order.pull_events())

The events are stored by the same transaction as the change, so an event exists if and only if the change was
committed. Publishing to the bus happens later, from the stored rows, by the relay.
"""

from collections.abc import Sequence
from typing import Protocol

from kit.domain import DomainEvent


class EventOutbox(Protocol):
    async def add(self, events: Sequence[DomainEvent]) -> None: ...
