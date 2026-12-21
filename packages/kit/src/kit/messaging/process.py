"""The relay and consumer processes of a service: ``python -m <service> relay`` / ``consumer``.

Every service runs the same two things, so they live here once::

    case Role.RELAY:
        run_until_signal(serve_relay(service=SERVICE, postgres=settings.postgres, nats=nats,
                                     relay=from_env(RelaySettings), table=OUTBOX, stream=STREAM))
    case Role.CONSUMER:
        run_until_signal(serve_consumer(broker, service=SERVICE, container=container, streams=[...],
                                        dead_letters=DEAD_LETTERS, inbox=INBOX, settings=from_env(ConsumerSettings)))

Relay: connects, declares the service's stream (the publisher owns it) and runs three supervised loops — the relay,
its NOTIFY listener and the purge of old sent events. Any number of replicas may run; one publishes at a time.

Consumer: the broker comes with the service's subscriptions already registered. The process forwards dead letters,
waits until every stream it reads exists (other services declare them when their relay starts — the order in which
pods come up is not ours to choose), starts the subscriptions and purges old inbox marks. Replicas share each durable
consumer and split the events.
"""

import asyncio
import itertools
import logging
import signal
from collections.abc import Coroutine, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

from dishka import AsyncContainer
from dishka_faststream import setup_dishka
from faststream.nats import NatsBroker
from nats.js.errors import NotFoundError
from sqlalchemy import Table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kit.db.engine import create_engine, create_session_factory
from kit.heartbeat import HEARTBEAT_FILE, heartbeat
from kit.messaging.broker import StreamSpec, create_broker, declare_stream, jetstream
from kit.messaging.consumer import check_subscriptions, subscriptions_of
from kit.messaging.dead_letters import register_dead_letters
from kit.messaging.inbox import purge_inbox_once
from kit.messaging.outbox import notify_channel
from kit.messaging.publisher import JetStreamPublisher
from kit.messaging.relay import Relay
from kit.messaging.wakeup import PgWakeup
from kit.settings import ConsumerSettings, NatsSettings, PostgresSettings, RelaySettings
from kit.supervisor import backoff_delay, supervise

logger = logging.getLogger(__name__)


async def serve_relay(  # noqa: PLR0913 - the process is assembled from these, all keyword-only
    *,
    service: str,
    postgres: PostgresSettings,
    nats: NatsSettings,
    relay: RelaySettings,
    table: Table,
    stream: StreamSpec,
    heartbeat_file: Path = HEARTBEAT_FILE,
) -> None:
    """Run until cancelled; cancellation (SIGTERM via ``run_until_signal``) closes the broker and the pool."""
    async with heartbeat(heartbeat_file):
        name = f"{service}-relay"
        engine = create_engine(postgres, application_name=name)
        broker = create_broker(nats, name=name)
        try:
            await broker.connect()
            await declare_stream(broker, stream)
            wakeup = asyncio.Event()
            loop = Relay(
                create_session_factory(engine),
                table,
                JetStreamPublisher(broker, stream=stream.name, timeout_s=nats.publish_timeout_s),
                batch_size=relay.batch_size,
                poll_interval_s=relay.poll_interval_s,
                wakeup=wakeup,
            )
            listener = PgWakeup(postgres, channel=notify_channel(table), wakeup=wakeup, application_name=name)
            logger.info("relay started", extra={"stream": stream.name})
            async with asyncio.TaskGroup() as group:
                group.create_task(supervise("relay", loop.run))
                group.create_task(supervise("relay-wakeup", listener.run))
                group.create_task(
                    supervise(
                        "relay-purge",
                        lambda: loop.run_purge(
                            retention=timedelta(days=relay.retention_days),
                            batch=relay.purge_batch,
                            interval_s=relay.purge_interval_s,
                        ),
                    )
                )
        finally:
            await broker.stop()
            await engine.dispose()
            logger.info("relay stopped")


async def wait_for_streams(
    broker: NatsBroker, streams: Sequence[str], *, base_s: float = 1.0, cap_s: float = 30.0
) -> None:
    """Return once every stream exists; until then log what is missing and retry with a capped backoff."""
    js = jetstream(broker)
    for attempt in itertools.count(1):
        missing: list[str] = []
        for name in streams:
            try:
                await js.stream_info(name)
            except NotFoundError:
                missing.append(name)
        if not missing:
            return
        delay = backoff_delay(attempt, base_s=base_s, cap_s=cap_s)
        logger.warning("waiting for streams to be declared", extra={"missing": missing, "retry_in_s": round(delay, 1)})
        await asyncio.sleep(delay)


async def serve_consumer(  # noqa: PLR0913 - the process is assembled from these, all keyword-only
    broker: NatsBroker,
    *,
    service: str,
    container: AsyncContainer,
    streams: Sequence[str],
    dead_letters: StreamSpec,
    inbox: Table,
    settings: ConsumerSettings,
    heartbeat_file: Path = HEARTBEAT_FILE,
) -> None:
    """Run until cancelled; cancellation stops the subscriptions and closes the container.

    ``container`` must include ``FastStreamProvider``: handlers get their dependencies (``FromDishka``) in a scope of
    their own per event, the use case's unit of work and inbox among them.
    """
    async with heartbeat(heartbeat_file):
        postgres = await container.get(PostgresSettings)
        check_subscriptions(
            subscriptions_of(broker), service=service, pool_capacity=postgres.pool_size + postgres.max_overflow
        )
        register_dead_letters(broker, service=service, streams=streams, dead_letters=dead_letters)
        setup_dishka(container, broker=broker, auto_inject=True)
        try:
            await broker.connect()
            await declare_stream(broker, dead_letters)
            await wait_for_streams(broker, streams)
            await broker.start()
            logger.info("consumer started", extra={"streams": list(streams)})
            sessions = await container.get(async_sessionmaker[AsyncSession])
            retention = timedelta(days=settings.inbox_retention_days)

            async def purge() -> None:
                while True:
                    purged = await purge_inbox_once(sessions, inbox, retention=retention, batch=settings.purge_batch)
                    if purged:
                        logger.info("inbox marks purged", extra={"count": purged})
                    if purged < settings.purge_batch:
                        await asyncio.sleep(settings.purge_interval_s)

            await supervise("inbox-purge", purge)
        finally:
            await broker.stop()
            await container.close()
            logger.info("consumer stopped")


def run_until_signal(main: Coroutine[Any, Any, None]) -> None:
    """Run a process coroutine; SIGTERM and SIGINT cancel it, so its ``finally`` blocks release connections.

    Kubernetes stops a pod with SIGTERM; without a handler the interpreter dies at once and nothing is closed.
    """

    async def runner() -> None:
        task = asyncio.ensure_future(main)
        loop = asyncio.get_running_loop()
        for signum in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(signum, task.cancel)
        try:
            await task
        except asyncio.CancelledError:
            logger.info("stopped by signal")

    asyncio.run(runner())
