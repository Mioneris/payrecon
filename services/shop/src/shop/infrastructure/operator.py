"""The payment operator over HTTP: paymock's payments and feed for the merchant's key, the signed webhook events.

Infrastructure does not import bootstrap: the settings come as plain values, unwrapped by the provider. Failures are
sorted by whether a repeat may help: no answer, 5xx and 429 are ``OperatorUnavailableError`` (503 at the shop's edge,
the client repeats with the same key); any other 4xx is ``OperatorRejectedError``, the request itself is wrong.
"""

import logging
import uuid
from datetime import datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Annotated, Any, Final

import httpx2
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from kit.ids import Clock
from kit.webhooks import WebhookSignatureError, verify
from shop.application.ports import (
    FeedEvent,
    FeedPage,
    OperatorEvent,
    OperatorPayment,
    OperatorRejectedError,
    PaymentOutcome,
)
from shop.domain.errors import OperatorUnavailableError, WebhookSignatureInvalidError
from shop.domain.money import CURRENCY, Money

logger = logging.getLogger(__name__)

PAYMENTS_PATH: Final = "/v1/payments"
EVENTS_PATH: Final = "/v1/events"
IDEMPOTENCY_KEY_HEADER: Final = "Idempotency-Key"
# The journal keeps the raw type in varchar(64): a longer one is not an event of this operator.
MAX_EVENT_TYPE_LENGTH: Final = 64

EVENT_OUTCOMES: Final = {
    "payment.succeeded": PaymentOutcome.SUCCEEDED,
    "payment.failed": PaymentOutcome.FAILED,
    "payment.expired": PaymentOutcome.EXPIRED,
}
"""paymock's event types (``paymock.domain.events``); any other is journaled and rejected."""


class _PaymentIn(BaseModel):
    """What the shop reads of paymock's ``PaymentOut``; the rest is ignored."""

    model_config = ConfigDict(extra="ignore")

    id: uuid.UUID
    client_secret: str
    status: str


class _PaymentObjectIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: uuid.UUID
    merchant_reference: str
    amount: Decimal
    currency: str


class _EventDataIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    object: _PaymentObjectIn


class _EventIn(BaseModel):
    """paymock's ``EventOut`` as the webhook delivers it; ``seq`` and the moments are not the shop's concern."""

    model_config = ConfigDict(extra="ignore")

    id: uuid.UUID
    type: Annotated[str, Field(max_length=MAX_EVENT_TYPE_LENGTH)]
    data: _EventDataIn

    def to_event(self) -> OperatorEvent:
        payment = self.data.object
        return OperatorEvent(
            event_id=self.id,
            type=self.type,
            outcome=EVENT_OUTCOMES.get(self.type),
            payment_id=payment.id,
            merchant_reference=payment.merchant_reference,
            amount=payment.amount,
            currency=payment.currency,
        )


class _FeedEventIn(_EventIn):
    """An event of the feed: the webhook's body and the moment the operator wrote it."""

    created_at: datetime


class _FeedPageIn(BaseModel):
    """paymock's ``EventPageOut``; ``limit`` and ``offset`` are the request's echo."""

    model_config = ConfigDict(extra="ignore")

    items: list[_FeedEventIn]
    total: Annotated[int, Field(ge=0)]


class PaymockOperator:
    """``webhook_secret`` is ``None`` in a role that receives no webhook: ``parse_event`` is then a defect of wiring."""

    def __init__(
        self,
        *,
        client: httpx2.AsyncClient,
        base_url: str,
        api_key: str,
        webhook_secret: str | None,
        clock: Clock,
    ) -> None:
        self._client = client
        self._payments_url = f"{base_url.rstrip('/')}{PAYMENTS_PATH}"
        self._events_url = f"{base_url.rstrip('/')}{EVENTS_PATH}"
        self._api_key = api_key
        self._webhook_secret = webhook_secret
        self._clock = clock

    async def create_payment(self, *, idempotency_key: str, merchant_reference: str, amount: Money) -> OperatorPayment:
        body = {"amount": str(amount.amount), "currency": CURRENCY, "merchant_reference": merchant_reference}
        response = await self._send(
            "POST", self._payments_url, json=body, headers={IDEMPOTENCY_KEY_HEADER: idempotency_key}
        )
        return self._payment(response)

    async def get_payment(self, payment_id: uuid.UUID) -> OperatorPayment:
        return self._payment(await self._send("GET", f"{self._payments_url}/{payment_id}"))

    async def list_events(self, *, offset: int, limit: int) -> FeedPage:
        response = await self._send("GET", self._events_url, params={"limit": limit, "offset": offset})
        try:
            page = _FeedPageIn.model_validate_json(response.content)
        except ValidationError as error:
            # A page the shop cannot read tells nothing about where the feed is: the run cannot go on now.
            logger.error(  # noqa: TRY400 - the operator's answer is the defect, not our code
                "operator answered a feed page the shop cannot read", extra={"response_code": response.status_code}
            )
            raise OperatorUnavailableError from error
        return FeedPage(
            items=[FeedEvent(event=item.to_event(), created_at=item.created_at) for item in page.items],
            total=page.total,
        )

    def parse_event(self, body: bytes, signature: str | None) -> OperatorEvent | None:
        if self._webhook_secret is None:
            msg = "this process takes no operator webhook: the operator is wired without its secret"
            raise RuntimeError(msg)
        if signature is None:
            logger.warning("operator webhook without a signature")
            raise WebhookSignatureInvalidError
        try:
            verify(self._webhook_secret, body, signature, now=int(self._clock.now().timestamp()))
        except WebhookSignatureError as error:
            # The reason helps whoever reads the log; the caller learns only that the signature does not hold.
            logger.warning("operator webhook signature refused", extra={"reason": str(error.reason)})
            raise WebhookSignatureInvalidError from error
        # The id is the signed body's: the event id header is not covered by the signature.
        try:
            event = _EventIn.model_validate_json(body)
        except ValidationError:
            return None
        return event.to_event()

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx2.Response:  # noqa: ANN401 - httpx's own kwargs
        headers = {"Authorization": f"Bearer {self._api_key}", **kwargs.pop("headers", {})}
        log = {"method": method, "url": url}
        try:
            response = await self._client.request(method, url, headers=headers, **kwargs)
        except httpx2.TimeoutException as error:
            logger.warning("operator did not answer in time", extra=log)
            raise OperatorUnavailableError from error
        except httpx2.TransportError as error:
            # Refused or broken connection, or an answer that is not HTTP: the operator is not reachable as such.
            logger.warning("operator is not reachable", extra={**log, "error": type(error).__name__})
            raise OperatorUnavailableError from error
        if response.status_code == HTTPStatus.TOO_MANY_REQUESTS or response.is_server_error:
            logger.warning("operator cannot serve now", extra={**log, "response_code": response.status_code})
            raise OperatorUnavailableError
        if response.is_error:
            raise OperatorRejectedError(response.status_code)
        return response

    @staticmethod
    def _payment(response: httpx2.Response) -> OperatorPayment:
        try:
            payment = _PaymentIn.model_validate_json(response.content)
        except ValidationError as error:
            # A success the shop cannot read: nothing is known about the payment, so the request cannot be served.
            logger.error(  # noqa: TRY400 - the operator's answer is the defect, not our code
                "operator answered a payment the shop cannot read", extra={"response_code": response.status_code}
            )
            raise OperatorUnavailableError from error
        return OperatorPayment(id=payment.id, client_secret=payment.client_secret, status=payment.status)
