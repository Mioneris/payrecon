"""Liveness and readiness for Kubernetes probes.

``/health`` answers while the process runs. ``/ready`` runs every readiness check: a pod whose database, broker or
cache is unreachable is taken out of traffic instead of failing requests.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Protocol

from fastapi import APIRouter
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class ReadinessCheck(Protocol):
    name: str

    async def check(self) -> None:
        """Return normally when the dependency is usable, raise otherwise."""
        ...


type ReadinessChecks = Callable[[], Awaitable[Sequence[ReadinessCheck]]]
"""Resolves the checks at probe time: they hold clients that exist only after the container has started."""


def health_router(checks: ReadinessChecks, *, timeout_s: float = 2.0) -> APIRouter:
    router = APIRouter(tags=["health"], include_in_schema=False)

    @router.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/ready")
    async def ready() -> JSONResponse:
        resolved = await checks()
        results = await asyncio.gather(*(_passes(check, timeout_s) for check in resolved))
        failed = [check.name for check, ok in zip(resolved, results, strict=True) if not ok]
        status = 503 if failed else 200
        return JSONResponse({"status": "unavailable" if failed else "ready", "failed": failed}, status_code=status)

    return router


async def _passes(check: ReadinessCheck, timeout_s: float) -> bool:
    """Run one check with a hard deadline.

    ``asyncio.wait_for`` is not enough: it awaits the cancelled check, and a driver blocked on a silent socket
    (asyncpg under SQLAlchemy) finishes cancelling only when the socket times out — the probe then hangs far past
    its deadline. Here the probe answers on time and the abandoned check is cancelled in the background.
    """
    task = asyncio.ensure_future(check.check())
    done, _ = await asyncio.wait({task}, timeout=timeout_s)
    if not done:
        task.cancel()
        task.add_done_callback(_consume_result)
        logger.warning("readiness check timed out", extra={"check": check.name, "timeout_s": timeout_s})
        return False
    if (error := task.exception()) is not None:
        logger.warning("readiness check failed", exc_info=error, extra={"check": check.name})
        return False
    return True


def _consume_result(task: asyncio.Future[None]) -> None:
    # Retrieve the outcome of an abandoned check so asyncio does not log "exception was never retrieved".
    if not task.cancelled():
        task.exception()
