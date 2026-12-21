"""``python -m restart arrange | confirm STATE | verify STATE`` — the phases of the restart scenario (D-0041).

- ``arrange`` (the shop is up): a fresh buyer and a top-up of 40.00 at the operator;
- ``confirm`` (the shop is stopped): the buyer pays by card; the operator's first webhook attempt fails against the
  stopped shop and is scheduled again;
- ``verify`` (the shop is started again): the old token is refused — a new process, its signing key is in memory
  (D-0013); after a new login the top-up is credited exactly once.

Each phase prints the state as one JSON line on stdout and its progress on stderr; a failed check exits 1.
"""

import json
import os
import secrets
import sys
from typing import Any

import flows
import httpx
import psycopg
from load.runner import arrange_customers

AMOUNT = "40.00"
TIMEOUT_S = 10.0
FAILED_ATTEMPT_WAIT_S = 30
# The operator retries after 10 s and 60 s; the scheduled reconciliation runs every 60 s. Either credits it.
CREDIT_WAIT_S = 90

type State = dict[str, Any]


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        sys.exit(f"{name} is not set: run through `docker compose --profile acceptance run --rm acceptance`")
    return value


def _log(message: str) -> None:
    sys.stderr.write(f"restart: {message}\n")


def _login(shop: httpx.Client, customer_id: str) -> str:
    return flows.ok(shop.post("/v1/demo/login", json={"customer_id": customer_id}))["access_token"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def arrange(shop: httpx.Client, _paymock: httpx.Client, _merchant: dict[str, str], _state: State) -> State:
    conninfo = psycopg.conninfo.make_conninfo(
        host=_env("POSTGRES_HOST"),
        port=_env("POSTGRES_PORT"),
        dbname=_env("POSTGRES_DB"),
        user=_env("POSTGRES_USER"),
        password=_env("POSTGRES_PASSWORD"),
    )
    (customer_id,) = arrange_customers(conninfo, f"restart-{secrets.token_hex(4)}", 1)
    token = _login(shop, customer_id)
    created = flows.top_up(shop, _bearer(token), AMOUNT)
    _log(f"top-up {created['id']} of {AMOUNT}, payment {created['payment_id']}")
    return {
        "customer_id": customer_id,
        "token": token,
        "top_up_id": created["id"],
        "payment_id": created["payment_id"],
        "client_secret": created["client_secret"],
    }


def confirm(_shop: httpx.Client, paymock: httpx.Client, merchant: dict[str, str], state: State) -> State:
    confirmed = flows.ok(flows.confirm(paymock, state["payment_id"], state["client_secret"]))
    assert confirmed["status"] == "succeeded", confirmed
    (failed,) = flows.wait_until(
        lambda: flows.deliveries(paymock, merchant, state["payment_id"]),
        lambda items: any(d["attempt"] >= 1 and d["last_failure"] for d in items),
        FAILED_ATTEMPT_WAIT_S,
    )
    assert failed["status"] == "scheduled", failed
    _log(f"attempt {failed['attempt']} against the stopped shop: {failed['last_failure']}")
    return {**state, "failed_attempt": failed["attempt"], "last_failure": failed["last_failure"]}


def verify(shop: httpx.Client, paymock: httpx.Client, merchant: dict[str, str], state: State) -> State:
    stale = shop.get("/v1/account", headers=_bearer(state["token"]))
    assert stale.status_code == httpx.codes.UNAUTHORIZED, f"old token after the restart: {stale.text}"
    assert stale.json()["code"] == "token_invalid", stale.text
    headers = _bearer(_login(shop, state["customer_id"]))

    top_up = flows.wait_top_up(shop, headers, state["top_up_id"], {"succeeded"}, CREDIT_WAIT_S)

    assert flows.balance(shop, headers) == AMOUNT
    ledger = flows.ledger_all(shop, headers)
    assert [(e["kind"], e["amount"], e["top_up_id"]) for e in ledger] == [("topup_credit", AMOUNT, state["top_up_id"])]
    attempts = [
        {"trigger": d["trigger"], "status": d["status"], "attempt": d["attempt"], "response_code": d["response_code"]}
        for d in flows.deliveries(paymock, merchant, state["payment_id"])
    ]
    _log(f"credited via {top_up['credited_via']}; old token refused; deliveries {attempts}")
    return {**state, "credited_via": top_up["credited_via"], "deliveries": attempts}


PHASES = {"arrange": arrange, "confirm": confirm, "verify": verify}


def main(argv: list[str]) -> int:
    takes_state = bool(argv) and argv[0] != "arrange"
    if not argv or argv[0] not in PHASES or len(argv) != 1 + takes_state:
        sys.exit("usage: python -m restart arrange | confirm STATE | verify STATE")
    phase = PHASES[argv[0]]
    state: State = json.loads(argv[1]) if takes_state else {}
    merchant = {"Authorization": f"Bearer {_env('PAYMOCK_MERCHANT_API_KEY')}"}
    with (
        httpx.Client(base_url=_env("SHOP_URL").rstrip("/"), timeout=TIMEOUT_S) as shop,
        httpx.Client(base_url=_env("PAYMOCK_URL").rstrip("/"), timeout=TIMEOUT_S) as paymock,
    ):
        try:
            state = phase(shop, paymock, merchant, state)
        except AssertionError as failure:
            _log(f"{argv[0]} FAILED: {failure}")
            return 1
    sys.stdout.write(json.dumps(state) + "\n")
    _log(f"{argv[0]} passed")
    return 0


sys.exit(main(sys.argv[1:]))
