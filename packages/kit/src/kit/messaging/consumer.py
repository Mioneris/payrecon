"""Consumer side of a JetStream subscription: retry pauses and the business flow in logs.

A handler that raises is redelivered after a pause that grows with the delivery number (1 s, 5 s, 30 s by default).
The server cannot do this by itself: a NAK without a delay is redelivered at once, so every attempt would burn out
in milliseconds. The middleware turns the handler's error into ``NackMessage(delay=...)``. After ``max_deliver``
attempts the server stops redelivering and emits an advisory; ``dead_letters`` keeps such an event aside.

A process applies one policy to all its subscriptions, and subscribes through ``event_subscriber``::

    policy = RetryPolicy()
    broker = create_broker(settings.nats, name="stock-consumer", middlewares=[retry_middleware(policy)])

    @event_subscriber(router, OrdersSubject.PLACED, stream="ORDERS", durable="stock-reserve", policy=policy)
    async def on_order_placed(...): ...

``event_subscriber`` fixes what every subscription of every service must get right:

- a durable **pull** consumer: replicas of the process share it and split the messages. A push consumer with a
  durable name cannot be scaled across replicas (FastStream warns about it at registration);
- the stream is referred to, never declared: it belongs to the publishing service;
- ``max_deliver`` and ``ack_wait`` follow the process's retry policy;
- the durable name starts with ``<service>-``: dead letters forward only their own service's consumers;
- events are handled concurrently, up to ``max_workers`` at a time: an event held up by a row lock or a slow
  dependency takes one slot, and the events after it keep flowing. Order is not kept — reactions already tolerate any
  order (inbox, the aggregate's state under ``FOR UPDATE``).

``max_deliver`` of an existing durable consumer is not updated by the client: a changed policy needs the consumer
recreated.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from weakref import WeakKeyDictionary

from faststream import BaseMiddleware
from faststream._internal.types import BrokerMiddleware
from faststream.exceptions import HandlerException, NackMessage
from faststream.message import StreamMessage
from faststream.nats import ConsumerConfig, JStream, NatsBroker, NatsPublishCommand, PullSub
from faststream.nats.broker.registrator import NatsRegistrator
from faststream.nats.subscriber.usecases import PullStreamSubscriber
from nats.aio.msg import Msg

from kit.logging import log_context

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    # Pause after the 1st, 2nd, ... failed delivery; one more delivery than pauses, then the event is dead.
    delays_s: tuple[float, ...] = (1.0, 5.0, 30.0)
    # How long the server waits for an answer before redelivering: longer than any handler runs.
    ack_wait_s: float = 30.0

    @property
    def max_deliver(self) -> int:
        return len(self.delays_s) + 1

    def delay_after(self, delivered: int) -> float:
        """Pause after the ``delivered``-th delivery failed (1-based)."""
        return self.delays_s[min(delivered, len(self.delays_s)) - 1]


def consumer_config(policy: RetryPolicy) -> ConsumerConfig:
    return ConsumerConfig(max_deliver=policy.max_deliver, ack_wait=policy.ack_wait_s)


# Events of one subscription handled at the same time. Each handler holds one database connection while it runs:
# the sum over a process's subscriptions must fit its pool (POSTGRES_POOL_SIZE + POSTGRES_MAX_OVERFLOW, 20 by default).
MAX_WORKERS = 4
# How long one fetch waits for messages before asking again.
PULL_TIMEOUT_S = 5.0


@dataclass(frozen=True, slots=True)
class Subscription:
    """What the consumer process checks of a subscription before it starts."""

    durable: str
    max_workers: int


# Subscriptions made by ``event_subscriber``, by their subscriber: read back from the broker the process gets.
_SUBSCRIPTIONS: WeakKeyDictionary[object, Subscription] = WeakKeyDictionary()


def subscriptions_of(broker: NatsBroker) -> list[Subscription]:
    return [_SUBSCRIPTIONS[subscriber] for subscriber in broker.subscribers if subscriber in _SUBSCRIPTIONS]


def check_subscriptions(subscriptions: Sequence[Subscription], *, service: str, pool_capacity: int) -> None:
    """Refuse a process that would run wrong rather than let it start.

    - A durable outside ``<service>-`` is never forwarded to dead letters: its failed events would vanish.
    - Each handler holds one database connection while it runs: more handlers than the pool holds would wait for a
      connection instead of a lock, and the waits would look like lock timeouts.
    """
    foreign = [item.durable for item in subscriptions if not item.durable.startswith(f"{service}-")]
    if foreign:
        msg = f"durable names must start with {service!r}-, or their dead letters are never forwarded: {foreign}"
        raise ValueError(msg)
    handlers = sum(item.max_workers for item in subscriptions)
    if handlers > pool_capacity:
        msg = (
            f"subscriptions run up to {handlers} handlers at once, the database pool holds {pool_capacity} connections"
        )
        raise ValueError(msg)


def event_subscriber(  # noqa: PLR0913 - keyword-only: every subscription names each of them
    registrar: NatsRegistrator,
    subject: str,
    *,
    stream: str,
    durable: str,
    policy: RetryPolicy,
    max_workers: int = MAX_WORKERS,
) -> PullStreamSubscriber:
    subscriber = registrar.subscriber(
        subject,
        stream=JStream(stream, declare=False),
        durable=durable,
        # A fetch takes no more than can be started at once: fetched events wait for a slot, and their ack_wait runs.
        pull_sub=PullSub(batch_size=max_workers, timeout=PULL_TIMEOUT_S),
        max_workers=max_workers,
        config=consumer_config(policy),
    )
    # A PullSub with max_workers matches only the catch-all overload; the factory returns a pull subscriber
    # (ConcurrentPullStreamSubscriber when max_workers > 1, which is one).
    if not isinstance(subscriber, PullStreamSubscriber):
        msg = f"expected a pull stream subscriber, got {type(subscriber).__name__}"
        raise TypeError(msg)
    _SUBSCRIPTIONS[subscriber] = Subscription(durable=durable, max_workers=max_workers)
    return subscriber


def retry_middleware(policy: RetryPolicy) -> BrokerMiddleware[Msg, NatsPublishCommand]:
    class EventConsumeMiddleware(BaseMiddleware[NatsPublishCommand, Msg]):
        async def consume_scope(self, call_next: Any, msg: StreamMessage[Msg]) -> Any:  # noqa: ANN401 - FastStream contract
            with log_context(correlation_id=msg.correlation_id):
                try:
                    return await call_next(msg)
                except HandlerException:
                    raise
                except Exception as exc:
                    raw = msg.raw_message
                    if not raw.reply:
                        # A core (non-JetStream) message has no delivery count and cannot be redelivered.
                        raise
                    delivered = raw.metadata.num_delivered
                    last = delivered >= policy.max_deliver
                    logger.warning(
                        "event handling failed",
                        exc_info=True,
                        extra={
                            "subject": raw.subject,
                            "delivered": delivered,
                            "max_deliver": policy.max_deliver,
                            "retry_in_s": None if last else policy.delay_after(delivered),
                        },
                    )
                    if last:
                        # Nothing to wait for: a NAK without delay lets the server announce max deliveries at once,
                        # and the event reaches dead letters now instead of after one more pause.
                        raise NackMessage from exc
                    raise NackMessage(delay=policy.delay_after(delivered)) from exc

    return EventConsumeMiddleware
