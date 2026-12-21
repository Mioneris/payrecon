"""NATS broker factory, stream declaration and readiness.

Every process of a service (relay, consumer, task worker) gets its broker here, so the delivery policy is the same
everywhere:

- a handler that raises is redelivered (``NACK_ON_ERROR``); FastStream's default would terminate the message for
  good on the first error. The pause between attempts is set by the retry middleware, not by the server;
- the connection is retried forever: a NATS restart must not leave a pod alive but deaf. The client gives up only on
  errors no retry fixes (bad credentials), and that is logged as critical;
- its service lines ("Received", "Processed") go to ``kit.messaging.access`` at DEBUG, through the kit's JSON
  logging: FastStream's default logger is ``faststream.access.*`` with its own plain-text handler and no propagation;
- the stream is declared by the service that publishes into it, explicitly, before publishing. Consumers of other
  services refer to it by name and never declare it: two declarations of one stream would fight over its config.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from faststream import AckPolicy
from faststream._internal.types import BrokerMiddleware
from faststream.exceptions import IncorrectState
from faststream.nats import NatsBroker, NatsPublishCommand
from nats.aio.msg import Msg
from nats.js import JetStreamContext
from nats.js.api import StreamConfig
from nats.js.errors import NotFoundError

from kit.settings import NatsSettings

logger = logging.getLogger(__name__)

# How long JetStream remembers a message id to drop a repeat. It must cover the longest gap between a publish and
# its retry: a relay transaction rolled back after PubAck is retried on its next cycle, well within two minutes.
DEFAULT_DUPLICATE_WINDOW_S = 120.0
# How long a stream keeps an event. Every consumer has handled it within seconds (or moved it to dead letters within a
# minute); the week covers a consumer that was down that long. Without a limit a stream keeps everything forever: the
# staging store is a 2 Gi volume, and a new durable consumer would replay the whole history.
DEFAULT_MAX_AGE_S = 7 * 24 * 3600.0
# Dead letters wait for a human: a month to look at them.
DEAD_LETTER_MAX_AGE_S = 30 * 24 * 3600.0


@dataclass(frozen=True, slots=True)
class StreamSpec:
    """A service's event stream: ``<SERVICE>`` named, subjects ``<service>.>`` by convention."""

    name: str
    subjects: tuple[str, ...]
    duplicate_window_s: float = DEFAULT_DUPLICATE_WINDOW_S
    max_age_s: float = DEFAULT_MAX_AGE_S


async def _on_disconnected() -> None:
    logger.warning("nats disconnected, reconnecting")


async def _on_reconnected() -> None:
    logger.info("nats reconnected")


async def _on_closed() -> None:
    # With unlimited reconnects the connection closes only on an error retries cannot fix, or on shutdown.
    logger.critical("nats connection closed")


def create_broker(
    settings: NatsSettings,
    *,
    name: str,
    middlewares: Sequence[BrokerMiddleware[Msg, NatsPublishCommand]] = (),
) -> NatsBroker:
    return NatsBroker(
        settings.servers,
        name=name,
        max_reconnect_attempts=-1,
        disconnected_cb=_on_disconnected,
        reconnected_cb=_on_reconnected,
        closed_cb=_on_closed,
        ack_policy=AckPolicy.NACK_ON_ERROR,
        middlewares=middlewares,
        logger=logging.getLogger("kit.messaging.access"),
        # A line per message is noise at INFO. A failed handling is not lost below it: the retry middleware logs it
        # at WARNING with the traceback before turning it into a NAK.
        log_level=logging.DEBUG,
    )


def jetstream(broker: NatsBroker) -> JetStreamContext:
    """JetStream context of a connected broker: stream management and direct reads (dead letters, tests)."""
    return broker.config.broker_config.connection_state.stream


async def declare_stream(broker: NatsBroker, spec: StreamSpec) -> None:
    """Create the stream or bring an existing one to ``spec``; safe to run on every start of every replica."""
    js = jetstream(broker)
    config = StreamConfig(
        name=spec.name,
        subjects=list(spec.subjects),
        duplicate_window=spec.duplicate_window_s,
        max_age=spec.max_age_s,
    )
    try:
        await js.stream_info(spec.name)
    except NotFoundError:
        await js.add_stream(config)  # pyright: ignore[reportUnknownMemberType] - nats-py leaves **params untyped
        logger.info("stream created", extra={"stream": spec.name})
        return
    await js.update_stream(config)  # pyright: ignore[reportUnknownMemberType] - nats-py leaves **params untyped


class BrokerReadiness:
    name = "nats"

    def __init__(self, broker: NatsBroker) -> None:
        self._broker = broker

    async def check(self) -> None:
        try:
            connected = self._broker.connection.is_connected
        except IncorrectState:
            connected = False
        if not connected:
            msg = "nats is not connected"
            raise ConnectionError(msg)
