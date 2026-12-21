"""Dead letters: events a consumer failed on ``max_deliver`` times, kept aside for a human.

After the last attempt JetStream keeps the event in the source stream but stops delivering it, and announces it with
the advisory ``$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES.<stream>.<consumer>``. The consuming service listens to the
advisories of the streams it reads, takes the event by its stream sequence and stores a copy in its own dead-letter
stream under ``dlq.<service>.<consumer>``, with where it came from in headers.

- One replica forwards each advisory: the subscription is a queue group.
- Only this service's consumers are forwarded: durable names start with ``<service>-`` by convention, and other
  services reading the same stream forward their own.
- A repeated advisory does not make a second copy: the copy's message id is ``<stream>:<consumer>:<seq>``.
- Headers are copied selectively: ``Nats-Expected-Stream`` of the original publish would make the copy fail.
"""

import logging
from collections.abc import Sequence
from typing import Any, cast

from faststream import AckPolicy
from faststream.nats import NatsBroker
from nats.js.api import Header

from kit.messaging.broker import StreamSpec, jetstream

logger = logging.getLogger(__name__)

ADVISORY = "$JS.EVENT.ADVISORY.CONSUMER.MAX_DELIVERIES"
# Headers of the original message that travel with the copy.
_KEPT_HEADERS = ("correlation_id",)


def register_dead_letters(
    broker: NatsBroker,
    *,
    service: str,
    streams: Sequence[str],
    dead_letters: StreamSpec,
    publish_timeout_s: float = 5.0,
) -> None:
    """Subscribe the forwarder; call before ``broker.start()``. ``dead_letters`` is declared by the service."""
    prefix = f"{service}-"

    async def forward(advisory: dict[str, Any]) -> None:
        stream, consumer, seq = advisory["stream"], advisory["consumer"], int(advisory["stream_seq"])
        if not consumer.startswith(prefix):
            return
        js = jetstream(broker)
        original = await js.get_msg(stream, seq=seq)
        # nats-py types RawStreamMsg.headers as a bare dict; the values are header strings.
        source_headers = cast("dict[str, str]", original.headers or {})  # pyright: ignore[reportUnknownMemberType]
        headers = {name: source_headers[name] for name in _KEPT_HEADERS if name in source_headers}
        headers |= {
            Header.MSG_ID: f"{stream}:{consumer}:{seq}",
            "Dlq-Stream": stream,
            "Dlq-Subject": original.subject,
            "Dlq-Consumer": consumer,
            "Dlq-Sequence": str(seq),
            "Dlq-Deliveries": str(advisory["deliveries"]),
        }
        await js.publish(
            f"dlq.{service}.{consumer}",
            original.data or b"",
            timeout=publish_timeout_s,
            stream=dead_letters.name,
            headers=headers,
        )
        logger.error(
            "event moved to dead letters",
            extra={"stream": stream, "consumer": consumer, "stream_seq": seq, "subject": original.subject},
        )

    for stream in streams:
        broker.subscriber(
            f"{ADVISORY}.{stream}.*",
            queue=f"{service}-dead-letters",
            # Advisories are core messages: there is nothing to acknowledge, any other policy logs an error.
            ack_policy=AckPolicy.MANUAL,
        )(forward)
