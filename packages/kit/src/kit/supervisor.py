"""Background work of a process that never gives up.

A loop that dies silently leaves the pod alive and healthy-looking while nothing is relayed or consumed. Here a
failure is logged every time and the loop is restarted with a capped, jittered backoff for as long as the process
lives; only cancellation — the process stopping — ends supervision.
"""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


def backoff_delay(attempt: int, *, base_s: float, cap_s: float) -> float:
    """Delay before the ``attempt``-th restart (1-based): exponential, capped, jitter in its upper half."""
    ceiling = min(cap_s, base_s * 2 ** (attempt - 1))
    return random.uniform(ceiling / 2, ceiling)  # noqa: S311 - jitter, not cryptography


async def supervise(name: str, run: Callable[[], Awaitable[None]], *, base_s: float = 1.0, cap_s: float = 30.0) -> None:
    attempt = 0
    while True:
        started = time.monotonic()
        try:
            await run()
            logger.error("background work returned on its own, restarting", extra={"work": name})
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("background work failed", extra={"work": name})
        # A loop that ran longer than the cap was healthy for a while: its next failure starts the backoff over.
        attempt = 1 if time.monotonic() - started > cap_s else attempt + 1
        await asyncio.sleep(backoff_delay(attempt, base_s=base_s, cap_s=cap_s))
