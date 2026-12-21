"""Acceptance: HTTP against the running dev compose. Service URLs come from the environment (docker-compose.yml).

Every run arranges its own customers straight in PostgreSQL (D-0023) and logs them in through the demo login; every
check after that goes through HTTP only.
"""

import itertools
import os
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import psycopg
import pytest

TIMEOUT_S = 10.0
CUSTOMERS_SQL = Path(__file__).parent / "sql" / "customers.sql"


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        # A missing variable is a broken run, not a skipped one.
        pytest.fail(f"{name} is not set: run through `docker compose --profile acceptance run --rm acceptance`")
    return value


def _url(name: str) -> str:
    return _env(name).rstrip("/")


@dataclass(frozen=True, slots=True)
class Buyer:
    """A customer of this run, logged in: ``headers`` carry its bearer token."""

    id: str
    name: str
    headers: dict[str, str]


@pytest.fixture(scope="session")
def run_id() -> str:
    """Short id of this run: the prefix of its customers' names, so a run's data is told apart in the database."""
    return secrets.token_hex(4)


@pytest.fixture(scope="session")
def shop() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=_url("SHOP_URL"), timeout=TIMEOUT_S) as client:
        yield client


@pytest.fixture(scope="session")
def paymock() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=_url("PAYMOCK_URL"), timeout=TIMEOUT_S) as client:
        yield client


@pytest.fixture(scope="session")
def paymock_short_ttl() -> Iterator[httpx.Client]:
    """The second operator API with a 2 s payment TTL (D-0022): only for the expiry scenario."""
    with httpx.Client(base_url=_url("PAYMOCK_SHORT_TTL_URL"), timeout=TIMEOUT_S) as client:
        yield client


@pytest.fixture(scope="session")
def merchant_headers() -> dict[str, str]:
    """The shop's merchant key at the operator, as the shop would send it."""
    return {"Authorization": f"Bearer {_env('PAYMOCK_MERCHANT_API_KEY')}"}


@pytest.fixture(scope="session")
def panel_headers() -> dict[str, str]:
    """The shop's panel key: runs a manual reconciliation and reads its items."""
    return {"Authorization": f"Bearer {_env('SHOP_PANEL_KEY')}"}


@pytest.fixture(scope="session")
def webhook_secret() -> str:
    """The merchant's webhook secret: the suite replays an operator's event signed as the operator would."""
    return _env("PAYMOCK_MERCHANT_WEBHOOK_SECRET")


@pytest.fixture(scope="session")
def db() -> Iterator[psycopg.Connection]:
    conninfo = psycopg.conninfo.make_conninfo(
        host=_env("POSTGRES_HOST"),
        port=_env("POSTGRES_PORT"),
        dbname=_env("POSTGRES_DB"),
        user=_env("POSTGRES_USER"),
        password=_env("POSTGRES_PASSWORD"),
    )
    with psycopg.connect(conninfo, autocommit=True) as conn:
        yield conn


@pytest.fixture(scope="session")
def customer_factory(run_id: str, db: psycopg.Connection, shop: httpx.Client) -> Callable[[], Buyer]:
    """Makes a new customer of this run with a zero balance and logs it in."""
    sql = CUSTOMERS_SQL.read_text()
    sequence = itertools.count(1)

    def make() -> Buyer:
        prefix = f"acc-{run_id}-{next(sequence):03d}"
        rows = db.execute(sql, {"prefix": prefix, "count": 1}).fetchall()
        assert len(rows) == 1, rows
        customer_id, name = str(rows[0][0]), rows[0][1]

        response = shop.post("/v1/demo/login", json={"customer_id": customer_id})
        assert response.status_code == 200, response.text
        token = response.json()["access_token"]
        return Buyer(id=customer_id, name=name, headers={"Authorization": f"Bearer {token}"})

    return make


@pytest.fixture
def buyer(customer_factory: Callable[[], Buyer]) -> Buyer:
    """A fresh customer for one test: its orders, balance and ledger belong to that test alone."""
    return customer_factory()
