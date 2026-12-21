"""Publishing outbox rows to JetStream.

A publish returns only after the stream stored the message (PubAck). The message id is the event id, so JetStream
drops a repeat within the stream's duplicate window: a relay batch rolled back after the PubAck and published again
does not reach consumers twice. ``timeout`` is explicit because the relay publishes inside its claim transaction —
the timeout bounds how long that transaction stays open.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from faststream.nats import NatsBroker
from nats.js.api import Header


@dataclass(frozen=True, slots=True)
class OutboxMessage:
    event_id: uuid.UUID
    subject: str
    payload: dict[str, Any]
    correlation_id: str | None


class JetStreamPublisher:
    def __init__(self, broker: NatsBroker, *, stream: str, timeout_s: float) -> None:
        self._broker = broker
        self._stream = stream
        self._timeout_s = timeout_s

    async def publish(self, message: OutboxMessage) -> None:
        """Store the message in the stream or raise: a timeout, a subject no stream stores, a server error."""
        await self._broker.publish(
            message.payload,
            message.subject,
            stream=self._stream,
            headers={Header.MSG_ID: str(message.event_id)},
            correlation_id=message.correlation_id,
            timeout=self._timeout_s,
        )
