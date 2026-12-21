"""One level of the load ladder (D-0042): virtual users top up and pay until the deadline, then the drain.

The profile, per user and in a loop: top up 100.00 → confirm the operator's payment by card → place an order of
80.00 → pay it → read the account. Most users have an account of their own; ``hot`` users share one account, so their
payments and credits queue on its lock.

An operation is one step of the loop. Each of its HTTP attempts is a sample. A 503 with a code of the contract
(``busy``, ``overloaded``, ``operator_unavailable``) is the service refusing for now: the attempt is repeated after
``Retry-After`` (else 1 s) with the same key and the same order, until it passes or its 30 s run out — then the
operation is abandoned. Anything else not expected is ``unexpected``. Both fail the level.
"""

import asyncio
import datetime as dt
import multiprocessing
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import psycopg

CUSTOMERS_SQL = Path(__file__).parent.parent / "sql" / "customers.sql"
# Generous on purpose: a slow answer is measured, not cut off — the operation's own deadline bounds the wait.
REQUEST_TIMEOUT_S = 30.0
OPERATION_DEADLINE_S = 30.0
DEFAULT_RETRY_AFTER_S = 1.0
TOP_UP_AMOUNT = "100.00"
PRODUCT_SKU = "HEADPHONES-80"
PAGE_LIMIT = 100
UNAVAILABLE = 503
RETRIED_CODES = frozenset({"busy", "overloaded", "operator_unavailable"})
INSUFFICIENT_FUNDS = "insufficient_funds"
RECONCILIATION_IN_PROGRESS = "reconciliation_in_progress"
SUCCESS_CARD = "4242424242424242"
OK = "ok"
DONE, ABANDONED, UNEXPECTED = "done", "abandoned", "unexpected"
# The drain: webhooks first, then manual reconciliation runs for what is still pending.
WEBHOOK_DRAIN_S = 45.0
RECONCILIATION_DRAIN_S = 120.0
DRAIN_POLL_S = 1.0
DRAIN_CONCURRENCY = 20
FINAL_TOP_UP = frozenset({"succeeded", "failed", "expired"})
# A generator process drives this many users at most; it starts this long before the burst.
USERS_PER_PROCESS = 40
GENERATOR_START_S = 3.0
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


def _retry_after_s(response: httpx.Response) -> float:
    try:
        return max(0.0, float(response.headers.get("Retry-After", DEFAULT_RETRY_AFTER_S)))
    except ValueError:
        return DEFAULT_RETRY_AFTER_S


type Accept = Callable[[httpx.Response, int], str | None]


def expect(status: int) -> Accept:
    def accept(response: httpx.Response, _attempt: int) -> str | None:
        return OK if response.status_code == status else None

    return accept


def accept_pay(response: httpx.Response, _attempt: int) -> str | None:
    """Paid, or refused for the balance: the top-up's webhook may not have come yet. Counted apart."""
    if response.status_code == httpx.codes.OK:
        return OK
    if response.status_code == httpx.codes.UNPROCESSABLE_ENTITY and _code(response) == INSUFFICIENT_FUNDS:
        return INSUFFICIENT_FUNDS
    return None


def accept_confirm(response: httpx.Response, attempt: int) -> str | None:
    """Succeeded; on a repeat, a payment already succeeded by the attempt the client saw refused is the same success."""
    if response.status_code == httpx.codes.OK and response.json().get("status") == "succeeded":
        return OK
    if attempt > 1 and response.status_code == httpx.codes.CONFLICT:
        body = response.json()
        if body.get("code") == "payment_status_conflict" and body.get("extra", {}).get("status") == "succeeded":
            return OK
    return None


class User:
    def __init__(self, clients: Clients, customer: Customer, product_id: str, level: Level) -> None:
        self._clients = clients
        self._customer = customer
        self._product_id = product_id
        self._level = level

    async def operation(
        self, client: httpx.AsyncClient, endpoint: str, method: str, url: str, accept: Accept, **kwargs: Any
    ) -> httpx.Response | None:
        """Repeats the request through 503s of the contract until it passes or the deadline; the passed response."""
        hot = self._customer.hot
        deadline = time.perf_counter() + OPERATION_DEADLINE_S
        attempt = 0
        while True:
            attempt += 1
            started = time.perf_counter()
            try:
                response = await client.request(method, url, **kwargs)
            except httpx.HTTPError as exc:
                elapsed = (time.perf_counter() - started) * 1000
                self._sample(endpoint, started, elapsed, None, f"unexpected {type(exc).__name__}")
                self._level.operations.append(Operation(endpoint, UNEXPECTED, attempt, hot))
                return None
            elapsed = (time.perf_counter() - started) * 1000
            outcome = accept(response, attempt)
            if outcome is not None:
                self._sample(endpoint, started, elapsed, response.status_code, outcome)
                self._level.operations.append(Operation(endpoint, DONE, attempt, hot))
                return response
            code = _code(response)
            if response.status_code == UNAVAILABLE and code in RETRIED_CODES:
                self._sample(endpoint, started, elapsed, response.status_code, code)
                pause = _retry_after_s(response)
                if time.perf_counter() + pause > deadline:
                    self._level.operations.append(Operation(endpoint, ABANDONED, attempt, hot))
                    return None
                await asyncio.sleep(pause)
                continue
            self._sample(endpoint, started, elapsed, response.status_code, f"unexpected {response.status_code} {code}")
            self._level.operations.append(Operation(endpoint, UNEXPECTED, attempt, hot))
            return None

    def _sample(self, endpoint: str, started: float, elapsed_ms: float, status: int | None, outcome: str) -> None:
        self._level.samples.append(Sample(endpoint, started, elapsed_ms, status, outcome, self._customer.hot))

    async def cycle(self) -> None:
        shop, paymock, headers = self._clients.shop, self._clients.paymock, self._customer.headers
        key = {**headers, "Idempotency-Key": str(uuid.uuid4())}
        created = await self.operation(
            shop, TOP_UP, "POST", "/v1/top-ups", expect(201), headers=key, json={"amount": TOP_UP_AMOUNT}
        )
        if created is None:
            return
        top_up = created.json()
        card = {"number": SUCCESS_CARD, "exp_month": 12, "exp_year": dt.datetime.now(dt.UTC).year + 1, "cvc": "123"}
        confirmed = await self.operation(
            paymock,
            CONFIRM,
            "POST",
            f"/v1/payments/{top_up['payment_id']}/confirm",
            accept_confirm,
            json={"client_secret": top_up["client_secret"], "card": card},
        )
        if confirmed is None:
            return
        self._customer.confirmed.append(top_up["id"])
        placed = await self.operation(
            shop, PLACE, "POST", "/v1/orders", expect(201), headers=headers, json={"product_id": self._product_id}
        )
        if placed is None:
            return
        order_id = placed.json()["id"]
        paid = await self.operation(shop, PAY, "POST", f"/v1/orders/{order_id}/pay", accept_pay, headers=headers)
        if paid is None:
            return
        await self.operation(shop, ACCOUNT, "GET", "/v1/account", expect(200), headers=headers)

    async def loop(self, deadline: float) -> None:
        while time.perf_counter() < deadline:
            await self.cycle()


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


@dataclass(frozen=True, slots=True)
class Share:
    """One generator process's part of a burst: its users (owners may repeat — the hot customer) and the schedule.

    ``start_at`` and ``deadline`` are ``time.perf_counter`` values: CLOCK_MONOTONIC on Linux, one clock for every
    process of the container.
    """

    target: Target
    owners: list[Customer]
    start_at: float
    deadline: float


@dataclass(frozen=True, slots=True)
class ShareResult:
    samples: list[Sample]
    operations: list[Operation]
    confirmed: dict[str, list[str]]
    cpu_share: float  # CPU seconds of the process per second of its burst: near 1.0 — the generator is the limit
    ended_at: float


async def _run_share(share: Share) -> ShareResult:
    limits = httpx.Limits(max_connections=len(share.owners), max_keepalive_connections=len(share.owners))
    unique = list({id(owner): owner for owner in share.owners}.values())
    level = Level(users=len(share.owners), hot_users=0, customers=unique)
    async with (
        httpx.AsyncClient(base_url=share.target.shop_url, timeout=REQUEST_TIMEOUT_S, limits=limits) as shop,
        httpx.AsyncClient(base_url=share.target.paymock_url, timeout=REQUEST_TIMEOUT_S, limits=limits) as paymock,
    ):
        clients = Clients(shop, paymock, {})
        await asyncio.sleep(max(0.0, share.start_at - time.perf_counter()))
        cpu_started, wall_started = time.process_time(), time.perf_counter()
        async with asyncio.TaskGroup() as group:
            for owner in share.owners:
                group.create_task(User(clients, owner, share.target.product_id, level).loop(share.deadline))
        ended = time.perf_counter()
        cpu_share = (time.process_time() - cpu_started) / max(ended - wall_started, 1e-9)
    confirmed = {customer.id: customer.confirmed for customer in unique}
    return ShareResult(level.samples, level.operations, confirmed, cpu_share, ended)


def run_share(share: Share) -> ShareResult:
    """The entry of a generator process."""
    return asyncio.run(_run_share(share))


async def burst(level: Level, target: Target, duration_s: float, processes: int) -> list[float]:
    """``users`` users at once until the deadline, split over ``processes`` generator processes so the generator is
    not the limit; the last ``hot_users`` share the hot customer (the last one). Returns each process's CPU share.
    """
    ordinary, hot = level.customers[:-1], level.customers[-1]
    owners = [*ordinary, *([hot] * level.hot_users)]
    chunks = [owners[i::processes] for i in range(processes)]
    start_at = time.perf_counter() + GENERATOR_START_S  # the processes import and connect before the burst
    loop = asyncio.get_running_loop()
    with ProcessPoolExecutor(max_workers=processes, mp_context=multiprocessing.get_context("spawn")) as pool:
        results = await asyncio.gather(
            *(
                loop.run_in_executor(pool, run_share, Share(target, chunk, start_at, start_at + duration_s))
                for chunk in chunks
            )
        )
    by_id = {customer.id: customer for customer in level.customers}
    for result in results:
        level.samples.extend(result.samples)
        level.operations.extend(result.operations)
        for customer_id, top_up_ids in result.confirmed.items():
            by_id[customer_id].confirmed.extend(top_up_ids)
    level.window_s = max(result.ended_at for result in results) - start_at
    return [result.cpu_share for result in results]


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
