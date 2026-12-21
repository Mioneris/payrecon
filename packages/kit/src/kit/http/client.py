"""Outgoing HTTP client of a service: one ``httpx2.AsyncClient`` per process, opened and closed by the container.

Explicit timeouts (connect apart from the rest), no redirects (a webhook receiver that redirects is misconfigured,
and following it would send the signed body elsewhere), a ``User-Agent`` naming the service, and the flow's
correlation id on every request so the receiver's logs join the sender's.
"""

from typing import Final

import httpx2

from kit.http.middleware import CORRELATION_ID_HEADER
from kit.logging import current_correlation_id

DEFAULT_MAX_CONNECTIONS: Final = 100


async def _bind_correlation_id(request: httpx2.Request) -> None:
    correlation_id = current_correlation_id()
    if correlation_id and CORRELATION_ID_HEADER not in request.headers:
        request.headers[CORRELATION_ID_HEADER] = correlation_id


def create_http_client(
    *,
    service: str,
    timeout_s: float,
    connect_timeout_s: float,
    max_connections: int = DEFAULT_MAX_CONNECTIONS,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> httpx2.AsyncClient:
    """Client with the kit's defaults; the caller owns it and closes it with ``aclose``.

    ``transport`` is for tests (``httpx2.MockTransport``); production uses the default pool.
    """
    return httpx2.AsyncClient(
        timeout=httpx2.Timeout(timeout_s, connect=connect_timeout_s),
        limits=httpx2.Limits(max_connections=max_connections),
        follow_redirects=False,
        headers={"User-Agent": f"payrecon/{service}"},
        event_hooks={"request": [_bind_correlation_id]},
        transport=transport,
    )
