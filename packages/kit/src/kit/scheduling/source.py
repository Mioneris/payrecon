"""Schedule store of a service: a NATS key-value bucket ``<service>-schedules``.

Taskiq-nats keeps one key per schedule and deletes it after a one-off schedule fires. The kit pins what its defaults
leave open:

- JSON, not Pickle (the taskiq-nats default): the store is readable by people and by other Python versions, and a
  schedule never unpickles code;
- the bucket must keep only the latest version of a key. With history > 1 the scheduler reads old revisions too:
  a cancelled action comes back and an outdated version runs. A bucket created elsewhere with more history is refused
  at start instead of being trusted;
- deleting a key leaves a marker that every read of the store walks through; ``purge_markers`` drops the old ones.
  The scheduler process calls it periodically.
"""

import logging
from collections.abc import Sequence

from taskiq import ScheduledTask
from taskiq.abc.schedule_source import ScheduleSource as TaskiqScheduleSource
from taskiq.serializers import JSONSerializer
from taskiq_nats import NATSKeyValueScheduleSource

from kit.settings import NatsSettings

logger = logging.getLogger(__name__)


def schedule_bucket(service: str) -> str:
    return f"{service}-schedules"


class ScheduleSource(NATSKeyValueScheduleSource):
    def __init__(self, settings: NatsSettings, *, service: str) -> None:
        super().__init__(
            settings.servers,
            bucket_name=schedule_bucket(service),
            serializer=JSONSerializer(),
            max_reconnect_attempts=-1,
        )

    async def startup(self) -> None:
        # Creates the bucket when missing; nats-py creates it with history=1 by default — checked below either way.
        await super().startup()
        history = (await self.kv.status()).history
        if history != 1:
            msg = f"schedule bucket {self.bucket_name} keeps history={history}; only history=1 is safe"
            raise RuntimeError(msg)

    async def purge_markers(self, *, older_than_s: int) -> None:
        """Drop the traces of removed schedules older than ``older_than_s`` (0 — all of them)."""
        await self.kv.purge_deletes(olderthan=older_than_s)

    async def shutdown(self) -> None:
        # A process stopped before the store was opened has no connection to close.
        if getattr(self, "nats_client", None) is None:
            return
        await super().shutdown()


class PeriodicSource(TaskiqScheduleSource):
    """Periodic actions declared in the service's code: the same list on every start, nothing stored.

    Kept apart from the store on purpose: a periodic action is part of the release, not data — it cannot be cancelled
    or left behind by an old version, and it needs no task registered on the scheduler's own broker.
    """

    def __init__(self, schedules: Sequence[ScheduledTask]) -> None:
        self._schedules = list(schedules)

    async def get_schedules(self) -> list[ScheduledTask]:
        return list(self._schedules)
