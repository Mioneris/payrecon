"""Black-box layer: HTTP against the qa stand, side effects read from the stand database."""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest

from qa.kit import contract
from qa.kit.db import StandDB, stand_dsn
from qa.kit.http import Api, service_url


def pytest_sessionstart(session: pytest.Session) -> None:
    """A dead stand is a failed run, not a pile of skips."""
    for service in contract.get("stand.services"):
        url = service_url(service["name"]).rstrip("/") + service["health_path"]
        try:
            response = httpx.get(url, timeout=10.0)
        except httpx.HTTPError as exc:
            pytest.exit(f"qa stand '{service['name']}' unreachable at {url}: {exc}. Run `make stand-up`.", returncode=3)
        if response.status_code >= 500:
            pytest.exit(f"qa stand '{service['name']}' unhealthy: {url} -> HTTP {response.status_code}", returncode=3)


@pytest.fixture(scope="session")
def stand_db() -> Iterator[StandDB]:
    db = StandDB(stand_dsn())
    yield db
    db.close()


@pytest.fixture
def api(request: pytest.FixtureRequest) -> Iterator[Api]:
    client = Api(service_url(), request.node.nodeid)
    yield client
    client.close()
