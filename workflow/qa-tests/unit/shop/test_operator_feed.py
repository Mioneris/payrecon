"""The shop's adapter reads the operator's feed (`PaymockOperator.list_events`) and, in a role without the webhook
secret, refuses to parse a webhook (scratchpad-reconciliation.md § Design «Порт и адаптер оператора»; S3: found by
the pass over the code — the S1 set proves the feed only through the stand).

The transport is `httpx2.MockTransport` in the kit's own client factory, as in test_operator_adapter.py (the mock
point of the contract, `mock_points.operator_http`): the request is read as it would go on the wire. The key is
generated per run (T7).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from kit.http.client import create_http_client
from shop.application.ports import OperatorRejectedError, PaymentOutcome
from shop.domain.errors import OperatorUnavailableError
from shop.infrastructure.operator import PaymockOperator

BASE_URL = "http://operator.test/api/paymock"
MERCHANT_KEY = f"sk_unit_{uuid.uuid4().hex}"
WEBHOOK_KEY = f"whsec_unit_{uuid.uuid4().hex}"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
TOP_UP = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000c1")
PAYMENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000d1")
OTHER_PAYMENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000d2")
EVENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000e1")
OTHER_EVENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000e2")


class _Clock:
    def now(self) -> datetime:
        return NOW


def _event(event_id: uuid.UUID, payment_id: uuid.UUID, event_type: str, seq: int, created_at: str) -> dict[str, Any]:
    """`EventOut` of paymock (services/paymock/src/paymock/presentation/http/schemas.py: EventOut)."""
    return {
        "id": str(event_id),
        "type": event_type,
        "seq": seq,
        "created_at": created_at,
        "data": {
            "object": {
                "id": str(payment_id),
                "merchant_reference": str(TOP_UP),
                "amount": "25.50",
                "currency": "USD",
                "status": "succeeded",
                "card_last4": "4242",
                "failure_code": None,
                "expires_at": "2026-12-21T12:15:00Z",
                "created_at": "2026-12-21T12:00:00Z",
                "updated_at": "2026-12-21T12:00:01Z",
            }
        },
    }


def _page(items: list[dict[str, Any]], *, total: int, limit: int = 2, offset: int = 40) -> dict[str, Any]:
    """`EventPageOut`: the items, the whole feed's length and the request's echo."""
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def _run(
    handler: Callable[[httpx2.Request], httpx2.Response],
    call: Callable[[PaymockOperator], Coroutine[Any, Any, Any]],
    *,
    webhook_secret: str | None = WEBHOOK_KEY,
) -> Any:
    async def go() -> Any:
        client = create_http_client(
            service="shop", timeout_s=5.0, connect_timeout_s=2.0, transport=httpx2.MockTransport(handler)
        )
        try:
            operator = PaymockOperator(
                client=client, base_url=BASE_URL, api_key=MERCHANT_KEY, webhook_secret=webhook_secret, clock=_Clock()
            )
            return await call(operator)
        finally:
            await client.aclose()

    return asyncio.run(go())


def _list(operator: PaymockOperator) -> Coroutine[Any, Any, Any]:
    return operator.list_events(offset=40, limit=2)


def _answers(code: int, body: Any) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(code, json=body)

    return handler


def _raises(error: Exception) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        raise error

    return handler


def test_c1_feed_page_is_read_with_the_key_offset_and_limit():
    """The adapter asks `GET {base}/v1/events?limit&offset` with the merchant's key and gives the events in the
    feed's order with the moment each was written, the payment they name and the whole feed's length."""
    seen: list[httpx2.Request] = []
    body = _page(
        [
            _event(EVENT, PAYMENT, "payment.succeeded", 41, "2026-12-21T12:00:01Z"),
            _event(OTHER_EVENT, OTHER_PAYMENT, "payment.expired", 42, "2026-12-21T12:15:02Z"),
        ],
        total=57,
    )

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=body)

    page = _run(handler, _list)

    assert len(seen) == 1
    request = seen[0]
    assert request.method == "GET"
    assert (request.url.host, request.url.path) == ("operator.test", "/api/paymock/v1/events")
    assert dict(request.url.params) == {"limit": "2", "offset": "40"}
    assert request.headers["Authorization"] == f"Bearer {MERCHANT_KEY}"
    assert page.total == 57
    assert [item.event.event_id for item in page.items] == [EVENT, OTHER_EVENT]
    first, second = page.items
    assert first.created_at == datetime(2026, 12, 21, 12, 0, 1, tzinfo=UTC)
    assert (first.event.type, first.event.outcome) == ("payment.succeeded", PaymentOutcome.SUCCEEDED)
    assert (first.event.payment_id, first.event.merchant_reference) == (PAYMENT, str(TOP_UP))
    assert (first.event.amount, first.event.currency) == (Decimal("25.50"), "USD")
    assert (second.event.outcome, second.event.payment_id) == (PaymentOutcome.EXPIRED, OTHER_PAYMENT)


def test_c2_event_of_an_unknown_type_is_an_item_without_outcome_not_an_error():
    """A type the shop does not know is kept raw with `outcome = None` (the run lists it `unknown_payment`); the page
    is not refused for it."""
    body = _page([_event(EVENT, PAYMENT, "payment.disputed", 41, "2026-12-21T12:00:01Z")], total=41)

    page = _run(_answers(200, body), _list)

    (item,) = page.items
    assert (item.event.type, item.event.outcome) == ("payment.disputed", None)


@pytest.mark.parametrize(
    "handler",
    [
        pytest.param(_raises(httpx2.ReadTimeout("read timed out")), id="read_timeout"),
        pytest.param(_raises(httpx2.ConnectError("connection refused")), id="connection_error"),
        pytest.param(_answers(500, {"code": "internal", "message": "boom", "extra": {}}), id="http_500"),
        pytest.param(_answers(429, {"code": "rate_limited", "message": "slow down", "extra": {}}), id="http_429"),
    ],
)
def test_c3_no_answer_5xx_and_429_on_the_feed_are_operator_unavailable(handler):
    """The run ends `failed` / `operator_unavailable` on these: the error class decides it."""
    with pytest.raises(OperatorUnavailableError) as refused:
        _run(handler, _list)

    assert refused.value.code == "operator_unavailable"


@pytest.mark.parametrize("code", [401, 403, 422])
def test_c4_other_4xx_on_the_feed_is_operator_rejected(code):
    """The run ends `failed` / `operator_rejected`: a refusal, not a pause."""
    with pytest.raises(OperatorRejectedError):
        _run(_answers(code, {"code": "whatever", "message": "no", "extra": {}}), _list)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("<html>proxy page</html>", id="not_json"),
        pytest.param({"items": [], "limit": 2, "offset": 40}, id="no_total"),
        pytest.param({"items": [], "total": -1, "limit": 2, "offset": 40}, id="negative_total"),
        pytest.param(
            _page(
                [{k: v for k, v in _event(EVENT, PAYMENT, "payment.succeeded", 41, "x").items() if k != "created_at"}],
                total=41,
            ),
            id="event_without_created_at",
        ),
        pytest.param(
            _page([_event(EVENT, PAYMENT, "payment.succeeded", 41, "2026-12-21T12:00:01Z") | {"id": "nope"}], total=41),
            id="event_with_bad_id",
        ),
    ],
)
def test_c5_feed_page_the_shop_cannot_read_is_operator_unavailable(body):
    """A 2xx page the shop cannot read says nothing of where the feed is: `OperatorUnavailableError`, the run stops
    without moving the cursor — not a crash that would end the run `event_failed` and answer 500."""

    def handler(_request: httpx2.Request) -> httpx2.Response:
        if isinstance(body, str):
            return httpx2.Response(200, content=body.encode(), headers={"Content-Type": "text/html"})
        return httpx2.Response(200, content=json.dumps(body).encode(), headers={"Content-Type": "application/json"})

    with pytest.raises(OperatorUnavailableError):
        _run(handler, _list)


def test_c6_role_without_the_webhook_secret_refuses_to_parse_a_webhook():
    """The worker gets the operator without the webhook secret (T2): parsing a webhook there is a defect of wiring —
    `RuntimeError` before the body is looked at, never an event accepted unverified."""

    async def call(operator: PaymockOperator) -> Any:
        return operator.parse_event(b'{"id": "x"}', "t=1,v1=00")

    with pytest.raises(RuntimeError, match="without its secret"):
        _run(_answers(500, {}), call, webhook_secret=None)
