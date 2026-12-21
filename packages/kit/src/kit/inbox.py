"""Event inbox port: makes a consumer's reaction to an event happen once, however many times the event arrives.

The consumer use case checks the inbox inside its own unit of work, before acting::

    async with self.uow:
        if not await self.inbox.accept(consumer=CONSUMER, event_id=event.event_id):
            return  # already handled
        ...

The mark is written by the same transaction as the reaction: a failed attempt leaves no mark and the redelivery
is handled normally.
"""

import uuid
from typing import Protocol


class EventInbox(Protocol):
    async def accept(self, *, consumer: str, event_id: uuid.UUID) -> bool:
        """True the first time this consumer sees the event, False for every repeat."""
        ...
