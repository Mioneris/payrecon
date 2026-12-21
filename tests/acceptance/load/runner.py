"""One level of the load ladder (D-0042): the burst, the recovery right after it and the drain.

The burst itself — virtual users in the loop of the profile with the repeat of 503 — is the Go generator
``tests/acceptance/loadgen`` (D-0044); here it gets the users as JSON and gives back samples and operations. A sample
is one HTTP attempt: an answer the step expects is ``ok`` (a payment refused for the balance — ``insufficient_funds``),
a 503 of the contract is counted by its code and repeated, anything else is ``unexpected``. An operation is one step,
``done``, ``abandoned`` after 30 s of 503 or ``unexpected``.
"""

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import psycopg

CUSTOMERS_SQL = Path(__file__).parent.parent / "sql" / "customers.sql"
# Generous on purpose: a slow answer is measured, not cut off — the operation's own deadline bounds the wait.
REQUEST_TIMEOUT_S = 30.0
PRODUCT_SKU = "HEADPHONES-80"
PAGE_LIMIT = 100
UNAVAILABLE = 503
INSUFFICIENT_FUNDS = "insufficient_funds"
RECONCILIATION_IN_PROGRESS = "reconciliation_in_progress"
OK = "ok"
DONE, ABANDONED, UNEXPECTED = "done", "abandoned", "unexpected"
# The drain: webhooks first, then manual reconciliation runs for what is still pending.
WEBHOOK_DRAIN_S = 45.0
RECONCILIATION_DRAIN_S = 120.0
DRAIN_POLL_S = 1.0
DRAIN_CONCURRENCY = 20
FINAL_TOP_UP = frozenset({"succeeded", "failed", "expired"})
# The Go generator of the image (D-0044, tests/acceptance/loadgen); it starts this long after it is given the users.
LOADGEN = "loadgen"
LOADGEN_START_S = 1.0
# After the burst: the service answers at once again.
RECOVERY_PROBES = 10
RECOVERY_BUDGET_MS = 500.0

TOP_UP = "POST /top-ups"
CONFIRM = "POST /payments/{id}/confirm"
PLACE = "POST /orders"
PAY = "POST /orders/{id}/pay"
ACCOUNT = "GET /account"
ENDPOINTS = (TOP_UP, CONFIRM, PLACE, PAY, ACCOUNT)


@dataclass(frozen=True, slots=True)
class Sample:
    endpoint: str
    started_s: float
    elapsed_ms: float
    status: int | None
    outcome: str
    hot: bool


@dataclass(frozen=True, slots=True)
class Operation:
    endpoint: str
    result: str
    attempts: int
    hot: bool


@dataclass(slots=True)
class Customer:
    """A customer of the level; the hot one is shared by several users. ``confirmed`` — its top-ups paid by card."""

    id: str
    headers: dict[str, str]
    hot: bool
    confirmed: list[str] = field(default_factory=list[str])


@dataclass(frozen=True, slots=True)
class Drain:
    confirmed: int
    by_webhook: int
    by_reconciliation: int
    not_credited: list[str]
    seconds: float


@dataclass(frozen=True, slots=True)
class Recovery:
    ready_status: int | None
    probes_ms: list[float]
    problems: list[str]


@dataclass(slots=True)
class Level:
    users: int
    hot_users: int
    customers: list[Customer]
    samples: list[Sample] = field(default_factory=list[Sample])
    operations: list[Operation] = field(default_factory=list[Operation])
    window_s: float = 0.0


@dataclass(frozen=True, slots=True)
class Clients:
    shop: httpx.AsyncClient
    paymock: httpx.AsyncClient
    panel_headers: dict[str, str]


def arrange_customers(conninfo: str, prefix: str, count: int) -> list[str]:
    """The run's own customers with a zero balance (D-0023): the same SQL as the acceptance suite."""
    with psycopg.connect(conninfo, autocommit=True) as conn:
        rows = conn.execute(CUSTOMERS_SQL.read_text(), {"prefix": prefix, "count": count}).fetchall()
    return [str(row[0]) for row in rows]


def _code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body.get("code") if isinstance(body, dict) else None


async def login(shop: httpx.AsyncClient, customer_id: str) -> dict[str, str]:
    response = await shop.post("/v1/demo/login", json={"customer_id": customer_id})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def product_id(shop: httpx.AsyncClient) -> str:
    response = await shop.get("/v1/products", params={"limit": PAGE_LIMIT, "offset": 0})
    response.raise_for_status()
    (product,) = (p for p in response.json()["items"] if p["sku"] == PRODUCT_SKU)
    return product["id"]


@dataclass(frozen=True, slots=True)
class Target:
    shop_url: str
    paymock_url: str
    product_id: str


async def burst(level: Level, target: Target, duration_s: float) -> float:
    """``users`` users at once for ``duration_s``, driven by the Go generator (D-0044); the last ``hot_users`` share
    the hot customer (the last one). Fills the level's samples, operations and paid top-ups; returns the generator's
    CPU in cores over the burst.
    """
    ordinary, hot = level.customers[:-1], level.customers[-1]
    owners = [*ordinary, *([hot] * level.hot_users)]
    burst_in = {
        "shop_url": target.shop_url,
        "paymock_url": target.paymock_url,
        "product_id": target.product_id,
        "duration_s": duration_s,
        "start_delay_s": LOADGEN_START_S,
        "users": [{"customer_id": o.id, "authorization": o.headers["Authorization"], "hot": o.hot} for o in owners],
    }
    process = await asyncio.create_subprocess_exec(
        LOADGEN, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await process.communicate(json.dumps(burst_in).encode())
    if process.returncode != 0:
        message = f"{LOADGEN} exited {process.returncode}: {err.decode()[-2000:]}"
        raise RuntimeError(message)
    result = json.loads(out)
    level.samples.extend(Sample(**sample) for sample in result["samples"] or [])
    level.operations.extend(Operation(**operation) for operation in result["operations"] or [])
    by_id = {customer.id: customer for customer in level.customers}
    for customer_id, top_up_ids in (result["confirmed"] or {}).items():
        by_id[customer_id].confirmed.extend(top_up_ids or [])  # Go encodes an empty list as null
    level.window_s = result["wall_s"]
    return result["cpu_s"] / result["wall_s"] if result["wall_s"] > 0 else 0.0


async def recovery(clients: Clients, customer: Customer) -> Recovery:
    """Right after the burst: ready, and ``RECOVERY_PROBES`` reads of the account one by one, each within budget."""
    problems: list[str] = []
    ready = await clients.shop.get("/ready")
    if ready.status_code != httpx.codes.OK:
        problems.append(f"GET /ready {ready.status_code}: {ready.text[:200]}")
    probes: list[float] = []
    for _ in range(RECOVERY_PROBES):
        started = time.perf_counter()
        response = await clients.shop.get("/v1/account", headers=customer.headers)
        probes.append((time.perf_counter() - started) * 1000)
        if response.status_code != httpx.codes.OK:
            problems.append(f"GET /account {response.status_code}")
    slow = [ms for ms in probes if ms >= RECOVERY_BUDGET_MS]
    if slow:
        problems.append(f"{len(slow)} of {RECOVERY_PROBES} reads over {RECOVERY_BUDGET_MS:.0f} ms, max {max(slow):.0f}")
    return Recovery(ready.status_code, probes, problems)


async def _statuses(clients: Clients, pending: dict[str, Customer]) -> dict[str, dict]:
    gate = asyncio.Semaphore(DRAIN_CONCURRENCY)

    async def one(top_up_id: str, customer: Customer) -> tuple[str, dict]:
        async with gate:
            response = await clients.shop.get(f"/v1/top-ups/{top_up_id}", headers=customer.headers)
            response.raise_for_status()
            return top_up_id, response.json()

    return dict(await asyncio.gather(*(one(t, c) for t, c in pending.items())))


async def _reconcile(clients: Clients, deadline: float) -> None:
    """One manual reconciliation run to its end; waits out a scheduled run (409) and a lock wait (503)."""
    while time.perf_counter() < deadline:
        response = await clients.shop.post("/v1/reconciliation/runs", headers=clients.panel_headers)
        if response.status_code == httpx.codes.CREATED:
            return
        conflict = response.status_code == httpx.codes.CONFLICT and _code(response) == RECONCILIATION_IN_PROGRESS
        if not conflict and response.status_code != UNAVAILABLE:
            response.raise_for_status()
        await asyncio.sleep(DRAIN_POLL_S)


async def drain(clients: Clients, level: Level) -> Drain:
    """Every top-up paid by card is credited: by its webhook within 45 s, or else by manual reconciliation runs."""
    started = time.perf_counter()
    confirmed = {top_up_id: c for c in level.customers for top_up_id in c.confirmed}
    pending = dict(confirmed)
    final: dict[str, dict] = {}
    webhook_deadline = started + WEBHOOK_DRAIN_S
    reconciliation_deadline = webhook_deadline + RECONCILIATION_DRAIN_S
    while pending:
        now = time.perf_counter()
        if now >= reconciliation_deadline:
            break
        if now >= webhook_deadline:
            await _reconcile(clients, reconciliation_deadline)
        for top_up_id, top_up in (await _statuses(clients, pending)).items():
            if top_up["status"] in FINAL_TOP_UP:
                final[top_up_id] = top_up
                del pending[top_up_id]
        if pending:
            await asyncio.sleep(DRAIN_POLL_S)
    credited = [t for t in final.values() if t["status"] == "succeeded"]
    return Drain(
        confirmed=len(confirmed),
        by_webhook=sum(1 for t in credited if t["credited_via"] == "webhook"),
        by_reconciliation=sum(1 for t in credited if t["credited_via"] == "reconciliation"),
        not_credited=sorted([*pending, *(i for i, t in final.items() if t["status"] != "succeeded")]),
        seconds=time.perf_counter() - started,
    )
