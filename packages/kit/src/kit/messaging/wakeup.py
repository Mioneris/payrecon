# asyncpg ships no type stubs: its connection API is untyped for pyright. This module is its only direct user.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownLambdaType=false
"""Wake-up of the relay by PostgreSQL ``NOTIFY``.

A dedicated asyncpg connection, not one from the SQLAlchemy pool: asyncpg drops listeners when a connection goes
back to a pool, so a pooled LISTEN would silently stop hearing. It costs one database connection per relay pod.
Losing it loses only latency — the relay polls on a timer anyway — and ``run`` raises so the supervisor reconnects.
"""

import asyncio
import contextlib
import logging

import asyncpg

from kit.settings import PostgresSettings

logger = logging.getLogger(__name__)

# An idle LISTEN connection does not notice a dropped TCP link until something is sent over it.
PROBE_INTERVAL_S = 30.0
PROBE_TIMEOUT_S = 5.0


class PgWakeup:
    def __init__(
        self,
        settings: PostgresSettings,
        *,
        channel: str,
        wakeup: asyncio.Event,
        application_name: str,
    ) -> None:
        self._settings = settings
        self._channel = channel
        self._wakeup = wakeup
        self._application_name = application_name

    def _notified(self, *_: object) -> None:
        self._wakeup.set()

    async def run(self) -> None:
        """Listen until the connection breaks, then raise."""
        s = self._settings
        connection: asyncpg.Connection = await asyncpg.connect(
            host=s.host,
            port=s.port,
            user=s.user,
            password=s.password.get_secret_value(),
            database=s.db,
            timeout=s.connect_timeout_s,  # pyright: ignore[reportArgumentType] - inferred from asyncpg's int default
            server_settings={"application_name": f"{self._application_name}-listen"},
        )
        lost = asyncio.Event()
        connection.add_termination_listener(lambda _: lost.set())
        try:
            await connection.add_listener(self._channel, self._notified)
            # Whatever was committed while nobody listened would otherwise wait for the poll timer.
            self._wakeup.set()
            while not lost.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(lost.wait(), PROBE_INTERVAL_S)
                if not lost.is_set():
                    await connection.fetchval("SELECT 1", timeout=PROBE_TIMEOUT_S)
            msg = "LISTEN connection closed"
            raise ConnectionError(msg)
        finally:
            if not connection.is_closed():
                await connection.close(timeout=PROBE_TIMEOUT_S)
