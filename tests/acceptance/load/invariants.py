"""The invariants after a level, read over HTTP for every customer of it (black box: SQL only arranges customers).

- I1 — the ledger by id is a chain: each ``balance_after`` is the previous one plus the entry's ``amount``, from a
  zero balance, never below zero, and the last one is the account's balance;
- I2 — every top-up is credited at most once: the ledger's ``top_up_id`` are unique and are exactly the succeeded
  top-ups, and every top-up paid by card is among them;
- I3 — every order is debited at most once: the ledger's ``order_id`` are unique and are exactly the paid orders.
"""

import asyncio
from collections import Counter
from decimal import Decimal
from typing import Any

import httpx

from load.runner import PAGE_LIMIT, Customer

CONCURRENCY = 20

type Rows = list[dict[str, Any]]


async def _all_pages(shop: httpx.AsyncClient, url: str, headers: dict[str, str]) -> Rows:
    items: Rows = []
    while True:
        response = await shop.get(url, headers=headers, params={"limit": PAGE_LIMIT, "offset": len(items)})
        response.raise_for_status()
        page = response.json()
        items.extend(page["items"])
        if not page["items"] or len(items) >= page["total"]:
            return items


def _duplicates(values: list[str]) -> list[str]:
    return sorted(value for value, n in Counter(values).items() if n > 1)


def violations_of(customer: Customer, ledger: Rows, top_ups: Rows, orders: Rows, balance: str) -> list[str]:
    """What breaks I1–I3 for one customer; ``ledger`` is oldest first."""
    found: list[str] = []
    who = f"customer {customer.id}{' (hot)' if customer.hot else ''}"
    running = Decimal("0.00")
    for entry in ledger:
        running += Decimal(entry["amount"])
        after = Decimal(entry["balance_after"])
        if after != running:
            found.append(f"I1 {who}: entry {entry['id']} balance_after {after} != {running}")
            running = after
        if after < 0:
            found.append(f"I1 {who}: entry {entry['id']} balance_after {after} < 0")
    if running != Decimal(balance):
        found.append(f"I1 {who}: last balance_after {running} != account balance {balance}")

    credited = [e["top_up_id"] for e in ledger if e["kind"] == "topup_credit"]
    succeeded = {t["id"] for t in top_ups if t["status"] == "succeeded"}
    if repeated := _duplicates(credited):
        found.append(f"I2 {who}: top-ups credited twice {repeated}")
    if set(credited) != succeeded:
        found.append(
            f"I2 {who}: credited {sorted(set(credited) - succeeded)} not succeeded, "
            f"succeeded {sorted(succeeded - set(credited))} not credited"
        )
    if missing := sorted(set(customer.confirmed) - set(credited)):
        found.append(f"I2 {who}: paid by card, not credited {missing}")

    debited = [e["order_id"] for e in ledger if e["kind"] == "order_debit"]
    paid = {o["id"] for o in orders if o["status"] == "paid"}
    if repeated := _duplicates(debited):
        found.append(f"I3 {who}: orders debited twice {repeated}")
    if set(debited) != paid:
        found.append(
            f"I3 {who}: debited {sorted(set(debited) - paid)} not paid, paid {sorted(paid - set(debited))} not debited"
        )
    return found


async def check(shop: httpx.AsyncClient, customers: list[Customer]) -> list[str]:
    """I1–I3 over every customer of the level; empty — they hold."""
    gate = asyncio.Semaphore(CONCURRENCY)

    async def one(customer: Customer) -> list[str]:
        async with gate:
            ledger = list(reversed(await _all_pages(shop, "/v1/account/ledger", customer.headers)))
            top_ups = await _all_pages(shop, "/v1/top-ups", customer.headers)
            orders = await _all_pages(shop, "/v1/orders", customer.headers)
            account = await shop.get("/v1/account", headers=customer.headers)
            account.raise_for_status()
        return violations_of(customer, ledger, top_ups, orders, account.json()["balance"])

    found = await asyncio.gather(*(one(customer) for customer in customers))
    return [line for lines in found for line in lines]
