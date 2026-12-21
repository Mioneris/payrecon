"""``python -m load``: the load ladder of the shop (D-0042) — per level its customers, the burst, the recovery, the
drain and the invariants; the report of each level and the summary; exit 1 when any level fails.
"""

import argparse
import asyncio
import math
import os
import secrets
import sys
from dataclasses import dataclass

import httpx
import psycopg

from load import invariants
from load.report import Outcome, Summary, render_level, render_summary
from load.runner import (
    DRAIN_CONCURRENCY,
    REQUEST_TIMEOUT_S,
    USERS_PER_PROCESS,
    Clients,
    Customer,
    Level,
    Target,
    arrange_customers,
    burst,
    drain,
    login,
    product_id,
    recovery,
)

MIN_HOT_USERS = 2
HOT_SHARE = 5  # one user in five shares the hot account


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        sys.exit(f"{name} is not set: run through `docker compose --profile load run --rm load`")
    return value


def _levels(text: str) -> list[int]:
    try:
        levels = [int(part) for part in text.split(",")]
    except ValueError:
        message = f"not a list of numbers: {text!r}"
        raise argparse.ArgumentTypeError(message) from None
    if not levels or min(levels) <= MIN_HOT_USERS:
        message = f"every level is above {MIN_HOT_USERS} users"
        raise argparse.ArgumentTypeError(message)
    return levels


def _args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m load", description=__doc__)
    parser.add_argument("--levels", type=_levels, default=[10, 50, 150], help="users at once, per level (10,50,150)")
    parser.add_argument("--duration", type=float, default=30, help="seconds of each burst (default 30)")
    parser.add_argument("--hot", type=int, default=None, help="users on the hot account (default max(2, level // 5))")
    parser.add_argument("--p95-ms", type=float, default=500, help="budget of p95 on the first level (default 500)")
    parser.add_argument(
        "--users-per-process",
        type=int,
        default=USERS_PER_PROCESS,
        help=f"users one generator process drives at most (default {USERS_PER_PROCESS})",
    )
    args = parser.parse_args(argv)
    if args.duration <= 0 or args.users_per_process < 1:
        parser.error("duration is positive, users per process at least 1")
    if args.hot is not None and not 1 <= args.hot < min(args.levels):
        parser.error("hot is at least 1 and below the smallest level")
    return args


def _hot_users(args: argparse.Namespace, users: int) -> int:
    return args.hot if args.hot is not None else max(MIN_HOT_USERS, users // HOT_SHARE)


@dataclass(frozen=True, slots=True)
class Run:
    id: str
    conninfo: str
    target: Target
    duration_s: float
    users_per_process: int


async def _level(clients: Clients, run: Run, users: int, hot_users: int) -> Outcome:
    prefix = f"load-{run.id}-{users}"
    ids = await asyncio.to_thread(arrange_customers, run.conninfo, prefix, users - hot_users + 1)
    headers = await asyncio.gather(*(login(clients.shop, customer_id) for customer_id in ids))
    customers = [Customer(i, h, hot=False) for i, h in zip(ids[:-1], headers[:-1], strict=True)]
    customers.append(Customer(ids[-1], headers[-1], hot=True))
    level = Level(users=users, hot_users=hot_users, customers=customers)
    generator_cpu = await burst(level, run.target, run.duration_s, math.ceil(users / run.users_per_process))
    recovered = await recovery(clients, customers[0])
    drained = await drain(clients, level)
    violations = await invariants.check(clients.shop, customers)
    return Outcome(level=level, recovery=recovered, drain=drained, violations=violations, generator_cpu=generator_cpu)


async def ladder(args: argparse.Namespace) -> bool:
    conninfo = psycopg.conninfo.make_conninfo(
        host=_env("POSTGRES_HOST"),
        port=_env("POSTGRES_PORT"),
        dbname=_env("POSTGRES_DB"),
        user=_env("POSTGRES_USER"),
        password=_env("POSTGRES_PASSWORD"),
    )
    connections = max(args.levels) + DRAIN_CONCURRENCY
    limits = httpx.Limits(max_connections=connections, max_keepalive_connections=connections)
    shop_url, paymock_url = _env("SHOP_URL").rstrip("/"), _env("PAYMOCK_URL").rstrip("/")
    async with (
        httpx.AsyncClient(base_url=shop_url, timeout=REQUEST_TIMEOUT_S, limits=limits) as shop,
        httpx.AsyncClient(base_url=paymock_url, timeout=REQUEST_TIMEOUT_S, limits=limits) as paymock,
    ):
        clients = Clients(shop, paymock, {"Authorization": f"Bearer {_env('SHOP_PANEL_KEY')}"})
        target = Target(shop_url, paymock_url, await product_id(shop))
        run = Run(secrets.token_hex(4), conninfo, target, args.duration, args.users_per_process)
        summaries: list[Summary] = []
        for index, users in enumerate(args.levels):
            hot_users = _hot_users(args, users)
            outcome = await _level(clients, run, users, hot_users)
            header = [
                f"== level {users}: run {run.id} against {shop_url}",
                (
                    f"{users - hot_users} users on accounts of their own, {hot_users} users on one hot account, "
                    f"burst {args.duration:g} s"
                ),
                "loop per user: POST /top-ups 100.00 -> confirm by card -> POST /orders 80.00 -> pay -> GET /account",
                "503 busy / overloaded / operator_unavailable repeated after Retry-After, 30 s per operation",
            ]
            text, summary = render_level(outcome, args.p95_ms if index == 0 else None, header)
            sys.stdout.write(text + "\n")
            sys.stdout.flush()
            summaries.append(summary)
    sys.stdout.write(render_summary(summaries))
    return all(s.passed for s in summaries)


# The guard is needed: the generator processes are spawned and import this module again.
if __name__ == "__main__":
    sys.exit(0 if asyncio.run(ladder(_args(sys.argv[1:]))) else 1)
