"""The scheduler and worker processes of a service: ``python -m <service> scheduler`` / ``worker``.

Scheduler — one replica (Taskiq elects no leader): reads the schedule store every second (Taskiq's default of 60 s
would make a fresh action up to a minute late), kicks due actions into the tasks stream, and purges the traces of
removed schedules. A replica started by mistake is harmless: each action carries its own message id.

Worker — any number of replicas sharing the tasks consumer; actions get the service container per run.
"""

import asyncio
import logging
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from dishka import AsyncContainer
from dishka.integrations.taskiq import setup_dishka
from taskiq import AsyncBroker, ScheduledTask, TaskiqScheduler
from taskiq.api import run_receiver_task, run_scheduler_task

from kit.heartbeat import HEARTBEAT_FILE, heartbeat
from kit.scheduling.source import PeriodicSource, ScheduleSource
from kit.scheduling.tasks import create_task_broker
from kit.settings import NatsSettings
from kit.supervisor import supervise

logger = logging.getLogger(__name__)

# Traces of removed schedules younger than this are kept: a scheduler that just read a schedule may still delete it.
MARKER_AGE_S = 600
PURGE_INTERVAL_S = 600.0


async def serve_scheduler(
    *,
    service: str,
    nats: NatsSettings,
    periodic: Sequence[ScheduledTask] = (),
    update_interval_s: int = 1,
    heartbeat_file: Path = HEARTBEAT_FILE,
) -> None:
    """Run until cancelled; then close the store and the broker connections.

    ``periodic`` — actions that run again every interval (``every(...)``), such as the reconciliation that catches
    timers lost to a failed action. One scheduler replica runs them once per interval; a second one would double them
    (they carry no message id: a fixed id would make the duplicate window drop the next runs).
    """
    async with heartbeat(heartbeat_file):
        broker = create_task_broker(nats, service=service)
        broker.is_scheduler_process = True
        source = ScheduleSource(nats, service=service)
        scheduler = TaskiqScheduler(broker, sources=[source, PeriodicSource(periodic)])

        async def purge() -> None:
            while True:
                # The first purge waits a full interval: the store is opened by the scheduler loop below.
                await asyncio.sleep(PURGE_INTERVAL_S)
                await source.purge_markers(older_than_s=MARKER_AGE_S)

        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(
                    run_scheduler_task(
                        scheduler,
                        run_startup=True,
                        interval=timedelta(seconds=update_interval_s),
                        loop_interval=timedelta(seconds=1),
                    )
                )
                group.create_task(supervise("schedule-purge", purge))
        finally:
            await source.shutdown()
            await broker.shutdown()
            logger.info("scheduler stopped")


async def serve_worker(
    broker: AsyncBroker,
    *,
    container: AsyncContainer | None = None,
    heartbeat_file: Path = HEARTBEAT_FILE,
) -> None:
    """Run until cancelled. ``container`` gives actions their dependencies, one request scope per run."""
    async with heartbeat(heartbeat_file):
        if container is not None:
            setup_dishka(container, broker)
        broker.is_worker_process = True
        await broker.startup()
        try:
            await run_receiver_task(broker, run_startup=False)
        finally:
            await broker.shutdown()
            if container is not None:
                await container.close()
            logger.info("worker stopped")
