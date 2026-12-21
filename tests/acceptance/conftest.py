"""Acceptance: HTTP against the running dev compose. Service URLs come from the environment (docker-compose.yml)."""

import os
from collections.abc import Iterator

import httpx
import pytest

TIMEOUT_S = 10.0


def _url(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        # A missing URL is a broken run, not a skipped one.
        pytest.fail(f"{name} is not set: run through `docker compose --profile acceptance run --rm acceptance`")
    return value.rstrip("/")


@pytest.fixture(scope="session")
def shop() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=_url("SHOP_URL"), timeout=TIMEOUT_S) as client:
        yield client


@pytest.fixture(scope="session")
def paymock() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=_url("PAYMOCK_URL"), timeout=TIMEOUT_S) as client:
        yield client
