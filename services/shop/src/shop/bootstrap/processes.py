"""The service's background processes, assembled once: ``__main__`` runs them by role.

No relay and no consumer: the worker reads the operator's feed and purges the inbox by the scheduler's periodic actions.
"""

from datetime import timedelta

from kit.scheduling.process import serve_scheduler, serve_worker
from kit.scheduling.tasks import create_task_broker
from shop.bootstrap.container import SERVICE, worker_container
from shop.bootstrap.settings import SchedulerSettings, Settings, WorkerSettings
from shop.presentation.tasks import periodic, register_tasks


async def worker(settings: Settings, worker_settings: WorkerSettings) -> None:
    broker = create_task_broker(worker_settings.nats, service=SERVICE)
    register_tasks(broker)
    await serve_worker(broker, container=worker_container(settings, worker_settings))


async def scheduler(scheduler_settings: SchedulerSettings) -> None:
    """One replica: a second one would kick every run twice (the second finds the first live and skips)."""
    schedule = periodic(
        reconcile_every=timedelta(seconds=scheduler_settings.reconciliation.interval_s),
        purge_every=timedelta(seconds=scheduler_settings.inbox.purge_interval_s),
    )
    await serve_scheduler(service=SERVICE, nats=scheduler_settings.nats, periodic=schedule)
