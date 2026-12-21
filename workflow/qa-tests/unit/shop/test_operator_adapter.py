"""The shop's adapter of the payment operator (`PaymockOperator`) against a transport that plays paymock (R10-R12 of
scratchpad-top-up-webhook § Design «Infrastructure»; S1: written before the code).

The transport is `httpx2.MockTransport` inside a client made by the kit's own factory (`create_http_client`, the one
production uses): no network, the request the adapter builds is read as it would go on the wire. Not a mock of a
repository or of the domain — the adapter's job is the edge itself.

Interface the tests call (§ Design «Infrastructure» with what S1 fixed in the Decisions Log): infrastructure does not
import bootstrap (import-linter «Service layers»), so, like paymock's `HttpWebhookSender`, the adapter takes plain
values by keyword — `PaymockOperator(client=, base_url=, api_key=, webhook_secret=, clock=)`; `base_url` is
`OPERATOR_API_URL` (`…/api/paymock`), the adapter adds `/v1/payments`. `create_payment(idempotency_key=,
merchant_reference=, amount: Money)` and `get_payment(payment_id)` are coroutines returning `OperatorPayment(id,
client_secret, status)`; `parse_event(body, signature)` is plain. `OperatorRejectedError` and the DTOs live in
`shop.application.ports` (the use case catches the error), `OperatorUnavailableError` and
`WebhookSignatureInvalidError` in `shop.domain.errors`.

The key, the secrets of the payment and of the webhook are generated per run: test values, never literals (T7).

S1: written before `shop.infrastructure.operator` exists, so this file is not in the red record (a missing module is a
collection error, not a red); the int suites prove the adapter on the stand (test_top_ups c1-c3, test_top_up_flow).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx2
import pytest
from shop.infrastructure.operator import PaymockOperator

from kit.http.client import create_http_client
from shop.application.ports import OperatorPayment, OperatorRejectedError
from shop.domain.errors import OperatorUnavailableError, WebhookSignatureInvalidError
from shop.domain.money import Money

BASE_URL = "http://operator.test/api/paymock"
MERCHANT_KEY = f"sk_unit_{uuid.uuid4().hex}"
WEBHOOK_KEY = f"whsec_unit_{uuid.uuid4().hex}"
OTHER_WEBHOOK_KEY = f"whsec_other_{uuid.uuid4().hex}"
PAYMENT_SECRET = f"pi_unit_{uuid.uuid4().hex}"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
STAMP = int(NOW.timestamp())
TOP_UP = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000c1")
PAYMENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000d1")
EVENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000e1")


class _Clock:
    def now(self) -> datetime:
        return NOW


def _payment_body(status: str = "requires_payment") -> dict[str, Any]:
    """`PaymentObjectOut` of paymock (services/paymock/src/paymock/presentation/http/schemas.py:58-70)."""
    return {
        "id": str(PAYMENT),
        "merchant_reference": str(TOP_UP),
        "amount": "25.50",
        "currency": "USD",
        "status": status,
        "card_last4": None,
        "failure_code": None,
        "expires_at": "2026-12-21T12:15:00Z",
        "created_at": "2026-12-21T12:00:00Z",
        "updated_at": "2026-12-21T12:00:00Z",
    }


def _payment_out(status: str = "requires_payment") -> dict[str, Any]:
    """`PaymentOut`: the object plus the client secret (schemas.py:88-95)."""
    return _payment_body(status) | {"client_secret": PAYMENT_SECRET}


def _run(
    handler: Callable[[httpx2.Request], httpx2.Response],
    call: Callable[[PaymockOperator], Coroutine[Any, Any, Any]],
) -> Any:
    async def go() -> Any:
        client = create_http_client(
            service="shop", timeout_s=5.0, connect_timeout_s=2.0, transport=httpx2.MockTransport(handler)
        )
        try:
            operator = PaymockOperator(
                client=client, base_url=BASE_URL, api_key=MERCHANT_KEY, webhook_secret=WEBHOOK_KEY, clock=_Clock()
            )
            return await call(operator)
        finally:
            await client.aclose()

    return asyncio.run(go())


def _create(operator: PaymockOperator) -> Coroutine[Any, Any, Any]:
    return operator.create_payment(
        idempotency_key=str(TOP_UP), merchant_reference=str(TOP_UP), amount=Money(Decimal("25.50"))
    )


def _get(operator: PaymockOperator) -> Coroutine[Any, Any, Any]:
    return operator.get_payment(PAYMENT)


CALLS = [pytest.param(_create, id="create_payment"), pytest.param(_get, id="get_payment")]


# ---------------------------------------------------------------- R12: what goes on the wire


@pytest.mark.parametrize("code", [201, 200], ids=["created", "replayed"])
def test_c1_create_payment_sends_key_reference_and_sum_as_paymock_expects(code):
    """R12: POST `…/v1/payments` with `Authorization: Bearer <key>`, `Idempotency-Key` = merchant_reference = the
    top-up id, the sum as a string; 201 and paymock's replay 200 are the payment."""
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(code, json=_payment_out())

    payment = _run(handler, _create)

    (request,) = seen
    assert (request.method, request.url.host, request.url.path) == ("POST", "operator.test", "/api/paymock/v1/payments")
    assert request.headers["authorization"] == f"Bearer {MERCHANT_KEY}"
    assert request.headers["idempotency-key"] == str(TOP_UP)
    assert json.loads(request.content) == {"amount": "25.50", "currency": "USD", "merchant_reference": str(TOP_UP)}
    assert isinstance(payment, OperatorPayment)
    assert (payment.id, payment.client_secret) == (PAYMENT, PAYMENT_SECRET)


def test_c2_get_payment_reads_the_payment_with_the_key():
    """R12: GET `…/v1/payments/{id}` with the Bearer key; the answer is the payment with its client secret."""
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=_payment_out("succeeded"))

    payment = _run(handler, _get)

    (request,) = seen
    assert (request.method, request.url.path) == ("GET", f"/api/paymock/v1/payments/{PAYMENT}"), request.url
    assert request.headers["authorization"] == f"Bearer {MERCHANT_KEY}"
    assert (payment.id, payment.client_secret) == (PAYMENT, PAYMENT_SECRET)


# ---------------------------------------------------------------- R10: the operator is not there


def _raises(error: Exception) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        raise error

    return handler


def _answers(code: int) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(code, json={"code": "whatever", "message": "operator says no", "extra": {}})

    return handler


UNAVAILABLE = [
    pytest.param(_raises(httpx2.ReadTimeout("read timed out")), id="read_timeout"),
    pytest.param(_raises(httpx2.ConnectTimeout("connect timed out")), id="connect_timeout"),
    pytest.param(_raises(httpx2.ConnectError("connection refused")), id="connection_error"),
    pytest.param(_answers(500), id="http_500"),
    pytest.param(_answers(503), id="http_503"),
    pytest.param(_answers(429), id="http_429"),
]


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("handler", UNAVAILABLE)
def test_c3_timeout_connection_and_5xx_429_are_operator_unavailable(handler, call):
    """R10: a timeout, a broken connection, 5xx and 429 — `OperatorUnavailableError` (503 `operator_unavailable` at
    the edge; the top-up stays `created`)."""
    with pytest.raises(OperatorUnavailableError) as refused:
        _run(handler, call)

    assert refused.value.code == "operator_unavailable"


# ---------------------------------------------------------------- R11: the operator refuses


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("code", [422, 409, 401])
def test_c4_other_4xx_is_operator_rejected(code, call):
    """R11: 422, 409, 401 — `OperatorRejectedError` (not `OperatorUnavailableError`): the use case turns it into a
    `failed` top-up instead of a retry."""
    with pytest.raises(OperatorRejectedError):
        _run(_answers(code), call)


# ---------------------------------------------------------------- the event's signature (R13 on the adapter's side)


def _signed(raw: bytes, timestamp: int, key: str = WEBHOOK_KEY) -> str:
    digest = hmac.new(key.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def _event() -> bytes:
    """`EventOut` of paymock (schemas.py:122-133) for a succeeded payment."""
    body = {
        "id": str(EVENT),
        "type": "payment.succeeded",
        "seq": 7,
        "created_at": "2026-12-21T12:00:00Z",
        "data": {"object": _payment_body("succeeded") | {"card_last4": "4242"}},
    }
    return json.dumps(body).encode()


def _parse(raw: bytes, signature: str | None) -> Any:
    async def call(operator: PaymockOperator) -> Any:
        return operator.parse_event(raw, signature)

    return _run(_answers(500), call)


def test_c5_signed_event_is_parsed_into_the_operators_event():
    """The event of a valid signature (by the adapter's clock) gives its id, raw type, payment, reference, sum and
    currency; the id is the signed body's."""
    raw = _event()

    event = _parse(raw, _signed(raw, STAMP))

    assert event.event_id == EVENT
    assert (event.type, event.payment_id, event.merchant_reference) == ("payment.succeeded", PAYMENT, str(TOP_UP))
    assert (event.amount, event.currency) == (Decimal("25.50"), "USD")


@pytest.mark.parametrize("case", ["missing", "malformed", "older_than_300_s", "other_secret", "other_body"])
def test_c6_event_without_a_valid_signature_is_webhook_signature_invalid(case):
    """R13: no header, a malformed one, a stamp more than 300 s before the clock, another secret, a signature of
    another body — `WebhookSignatureInvalidError`, without the reason in `extra` (it goes to the log only)."""
    raw = _event()
    header = {
        "missing": None,
        "malformed": "garbage",
        "older_than_300_s": _signed(raw, STAMP - 301),
        "other_secret": _signed(raw, STAMP, OTHER_WEBHOOK_KEY),
        "other_body": _signed(raw + b" ", STAMP),
    }[case]

    with pytest.raises(WebhookSignatureInvalidError) as refused:
        _parse(raw, header)

    assert refused.value.code == "webhook_signature_invalid"
    assert "reason" not in (refused.value.extra or {})


# ---------------------------------------------------------------- S3: a success the shop cannot read


def _unreadable(content: bytes) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(201, content=content, headers={"Content-Type": "application/json"})

    return handler


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"<html>proxy page</html>", id="not_json"),
        pytest.param(json.dumps(_payment_out() | {"id": "not-a-uuid"}).encode(), id="bad_id"),
        pytest.param(
            json.dumps({k: v for k, v in _payment_out().items() if k != "client_secret"}).encode(), id="no_secret"
        ),
    ],
)
def test_c7_success_the_shop_cannot_read_is_operator_unavailable(content, call):
    """S3 (`operator.py:146-153`): a 2xx whose body is not a payment the shop can read — `OperatorUnavailableError`
    (503, safe to repeat), not a crash of the request and not a refusal that would fail the top-up."""
    with pytest.raises(OperatorUnavailableError) as refused:
        _run(_unreadable(content), call)

    assert refused.value.code == "operator_unavailable"
