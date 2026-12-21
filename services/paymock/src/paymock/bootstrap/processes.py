"""The service's background processes, assembled once: ``__main__`` runs them by role.

No relay and no consumer (D-0024): the worker polls the tables by the scheduler's periodic actions.
"""

from kit.scheduling.process import serve_scheduler, serve_worker
from kit.scheduling.tasks import create_task_broker
from kit.settings import NatsSettings
from paymock.bootstrap.container import SERVICE, worker_container
from paymock.bootstrap.settings import Settings, WorkerSettings
from paymock.presentation.tasks import PERIODIC, register_tasks


async def worker(settings: Settings, worker_settings: WorkerSettings) -> None:
    broker = create_task_broker(worker_settings.nats, service=SERVICE)
    deliver_task = register_tasks(broker)
    await serve_worker(broker, container=worker_container(settings, worker_settings, deliver_task))


async def scheduler(nats: NatsSettings) -> None:
    """One replica: a second one would run every periodic action twice (harmless, but twice the polling)."""
    await serve_scheduler(service=SERVICE, nats=nats, periodic=PERIODIC)
