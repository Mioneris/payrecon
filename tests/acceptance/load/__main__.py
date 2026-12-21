"""``python -m load``: arrange the run's customers, drive the shop API, print the report, exit 1 on FAIL."""

import argparse
import asyncio
import os
import secrets
import sys

import psycopg

from load.report import Thresholds, render
from load.runner import LoadParams, arrange_customers, run


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        sys.exit(f"{name} is not set: run through `docker compose --profile load run --rm load`")
    return value


def _args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m load", description=__doc__)
    parser.add_argument("--customers", type=int, default=50, help="customers of this run (default 50)")
    parser.add_argument("--concurrency", type=int, default=50, help="virtual users at once (default 50)")
    parser.add_argument("--duration", type=float, default=30, help="measured seconds (default 30)")
    parser.add_argument("--warmup", type=float, default=0, help="seconds before the measuring starts (default 0)")
    parser.add_argument("--p95-ms", type=float, default=500, help="budget: p95 of all endpoints (default 500)")
    parser.add_argument("--max-503-share", type=float, default=0.01, help="budget: share of 503 (default 0.01)")
    args = parser.parse_args(argv)
    if args.customers < 1 or args.concurrency < 1 or args.duration <= 0 or args.warmup < 0:
        parser.error("customers and concurrency are at least 1, duration is positive, warmup is not negative")
    return args


def main(argv: list[str]) -> int:
    args = _args(argv)
    run_id = secrets.token_hex(4)
    params = LoadParams(
        shop_url=_env("SHOP_URL").rstrip("/"),
        customers=args.customers,
        concurrency=args.concurrency,
        duration_s=args.duration,
        warmup_s=args.warmup,
    )
    conninfo = psycopg.conninfo.make_conninfo(
        host=_env("POSTGRES_HOST"),
        port=_env("POSTGRES_PORT"),
        dbname=_env("POSTGRES_DB"),
        user=_env("POSTGRES_USER"),
        password=_env("POSTGRES_PASSWORD"),
    )
    customer_ids = arrange_customers(conninfo, f"load-{run_id}", params.customers)
    samples, window_s = asyncio.run(run(params, customer_ids))

    header = [
        f"load run {run_id} against {params.shop_url}",
        (
            f"customers {params.customers}, concurrency {params.concurrency}, duration {params.duration_s:g} s, "
            f"warmup {params.warmup_s:g} s"
        ),
        "loop per user: GET /products -> POST /orders -> GET /orders/{id} -> GET /orders",
        "latency percentiles over the expected answers; 503 counted apart by code",
    ]
    text, passed = render(samples, window_s, header, Thresholds(p95_ms=args.p95_ms, max_503_share=args.max_503_share))
    sys.stdout.write(text)
    return 0 if passed else 1


sys.exit(main(sys.argv[1:]))
