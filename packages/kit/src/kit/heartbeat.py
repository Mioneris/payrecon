"""Liveness of a background process: a file its event loop renews, a check the pod's probe runs.

A background role (relay, consumer, worker, scheduler) has no HTTP to probe. Every ``serve_*`` of the kit holds
``heartbeat()`` from its first line: the file is renewed every ``BEAT_INTERVAL_S``, and a process whose event loop
hangs — a blocking call, a deadlock — stops renewing it. The pod's exec probe runs ``python -m kit.heartbeat`` and
fails once the file is older than ``MAX_AGE_S``; kubelet restarts the pod.

Only the event loop is checked (decision 2026-10-07): with NATS or the database down every pod would fail a probe
that checked them and restart, which heals nothing. Lost connections are covered by supervision, endless reconnects
and the reconciliations. The beat starts before any connection, so a consumer still waiting for another service's
stream is alive.
"""

import asyncio
import contextlib
import sys
import tempfile
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Final

from kit.supervisor import supervise

HEARTBEAT_FILE: Final = Path(tempfile.gettempdir()) / "heartbeat"
BEAT_INTERVAL_S: Final = 10.0
MAX_AGE_S: Final = 60.0


async def beat(path: Path = HEARTBEAT_FILE, *, interval_s: float = BEAT_INTERVAL_S) -> None:
    while True:
        await asyncio.to_thread(path.touch)
        await asyncio.sleep(interval_s)


@asynccontextmanager
async def heartbeat(path: Path = HEARTBEAT_FILE, *, interval_s: float = BEAT_INTERVAL_S) -> AsyncGenerator[None]:
    """Renew the heartbeat for as long as the block runs."""
    renewing = asyncio.create_task(supervise("heartbeat", lambda: beat(path, interval_s=interval_s)))
    try:
        yield
    finally:
        renewing.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await renewing


def is_alive(path: Path = HEARTBEAT_FILE, *, max_age_s: float = MAX_AGE_S) -> bool:
    try:
        renewed_at = path.stat().st_mtime
    except FileNotFoundError:
        return False
    return time.time() - renewed_at <= max_age_s


def main(argv: list[str]) -> int:
    """``python -m kit.heartbeat [path] [max_age_s]`` — exit 0 while the heartbeat is fresh, 1 otherwise."""
    path = Path(argv[1]) if len(argv) > 1 else HEARTBEAT_FILE
    max_age_s = float(argv[2]) if len(argv) > 2 else MAX_AGE_S  # noqa: PLR2004 - argv positions
    return 0 if is_alive(path, max_age_s=max_age_s) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
