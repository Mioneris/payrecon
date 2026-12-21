"""Virtual users against the shop: each loops catalog → place order → get order → list orders until the deadline.

A sample is one request: its endpoint, how long it took and what came back. An answer is ``ok`` when it has the
status the step expects; a 503 is counted by its ``code`` (``busy`` — a lock wait ran out, ``overloaded`` — the
process is at its in-flight limit); anything else, a transport error included, is ``unexpected``.
"""

import asyncio
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import psycopg

CUSTOMERS_SQL = Path(__file__).parent.parent / "sql" / "customers.sql"
TIMEOUT_S = 10.0
PAGE = {"limit": 20, "offset": 0}
UNAVAILABLE = 503
UNAVAILABLE_CODES = frozenset({"busy", "overloaded"})
OK = "ok"


@dataclass(frozen=True, slots=True)
class Sample:
    endpoint: str
    started_s: float
    elapsed_ms: float
    status: int | None
    outcome: str


@dataclass(frozen=True, slots=True)
class LoadParams:
    shop_url: str
    customers: int
    concurrency: int
    duration_s: float
    warmup_s: float


def arrange_customers(conninfo: str, prefix: str, count: int) -> list[str]:
    """The run's own customers with a zero balance (D-0023): the same SQL as the acceptance suite."""
    with psycopg.connect(conninfo, autocommit=True) as conn:
        rows = conn.execute(CUSTOMERS_SQL.read_text(), {"prefix": prefix, "count": count}).fetchall()
    return [str(row[0]) for row in rows]


def _outcome(response: httpx.Response, expected: int) -> str:
    if response.status_code == expected:
        return OK
    if response.status_code == UNAVAILABLE:
        try:
            code = response.json().get("code")
        except ValueError:
            code = None
        if code in UNAVAILABLE_CODES:
            return code
    return f"unexpected {response.status_code}"


class _User:
    def __init__(self, client: httpx.AsyncClient, token: str, samples: list[Sample]) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {token}"}
        self._samples = samples

    async def call(self, endpoint: str, method: str, url: str, expected: int, **kwargs: Any) -> httpx.Response | None:
        started = time.perf_counter()
        try:
            response = await self._client.request(method, url, headers=self._headers, **kwargs)
        except httpx.HTTPError as exc:
            elapsed = (time.perf_counter() - started) * 1000
            self._samples.append(Sample(endpoint, started, elapsed, None, f"unexpected {type(exc).__name__}"))
            return None
        elapsed = (time.perf_counter() - started) * 1000
        outcome = _outcome(response, expected)
        self._samples.append(Sample(endpoint, started, elapsed, response.status_code, outcome))
        return response if outcome == OK else None

    async def loop(self, deadline: float) -> None:
        turn = 0
        while time.perf_counter() < deadline:
            turn += 1
            catalog = await self.call("GET /products", "GET", "/v1/products", 200, params=PAGE)
            if catalog is None:
                continue
            products = catalog.json()["items"]
            product_id = products[turn % len(products)]["id"]
            placed = await self.call("POST /orders", "POST", "/v1/orders", 201, json={"product_id": product_id})
            if placed is not None:
                await self.call("GET /orders/{id}", "GET", f"/v1/orders/{placed.json()['id']}", 200)
            await self.call("GET /orders", "GET", "/v1/orders", 200, params=PAGE)


async def _login(client: httpx.AsyncClient, customer_id: str) -> str:
    response = await client.post("/v1/demo/login", json={"customer_id": customer_id})
    response.raise_for_status()
    return response.json()["access_token"]


async def run(params: LoadParams, customer_ids: list[str]) -> tuple[list[Sample], float]:
    """Logs the customers in, runs ``concurrency`` users for ``duration_s`` and returns the samples after the warmup
    with the measured window in seconds.
    """
    limits = httpx.Limits(max_connections=params.concurrency, max_keepalive_connections=params.concurrency)
    async with httpx.AsyncClient(base_url=params.shop_url, timeout=TIMEOUT_S, limits=limits) as client:
        tokens = await asyncio.gather(*(_login(client, customer_id) for customer_id in customer_ids))
        samples: list[Sample] = []
        started = time.perf_counter()
        deadline = started + params.warmup_s + params.duration_s
        users = [_User(client, tokens[i % len(tokens)], samples) for i in range(params.concurrency)]
        async with asyncio.TaskGroup() as group:
            for user in users:
                group.create_task(user.loop(deadline))
        window_start = started + params.warmup_s
        window_s = time.perf_counter() - window_start
    return [sample for sample in samples if sample.started_s >= window_start], window_s
