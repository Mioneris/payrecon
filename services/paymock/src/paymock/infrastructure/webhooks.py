"""Sending a webhook to the merchant: signed POST of the feed's form of the event (the ``WebhookSender`` port).

The body is serialized by the function bootstrap passes in (the feed's ``EventOut``): infrastructure does not import
presentation, and the webhook and the feed row keep one form. Every attempt is stamped and signed anew. Any transport
failure is an outcome of the attempt, never an exception: an exception would make the task middleware send again.
"""

import logging
from collections.abc import Callable
from typing import Final

import httpx2

from kit.ids import Clock
from kit.webhooks import signature_header
from paymock.application.ports import SendResult
from paymock.application.views import EventView
from paymock.domain.deliveries import DeliveryFailure

logger = logging.getLogger(__name__)

EVENT_ID_HEADER: Final = "Paymock-Event-Id"
SIGNATURE_HEADER: Final = "Paymock-Signature"


class HttpWebhookSender:
    def __init__(
        self,
        *,
        client: httpx2.AsyncClient,
        url: str,
        secret: str,
        serialize: Callable[[EventView], bytes],
        clock: Clock,
    ) -> None:
        self._client = client
        self._url = url
        self._secret = secret
        self._serialize = serialize
        self._clock = clock

    async def send(self, event: EventView) -> SendResult:
        body = self._serialize(event)
        headers = {
            "Content-Type": "application/json",
            EVENT_ID_HEADER: str(event.id),
            SIGNATURE_HEADER: signature_header(self._secret, body, int(self._clock.now().timestamp())),
        }
        log = {"event_id": str(event.id)}
        try:
            response = await self._client.post(self._url, content=body, headers=headers)
        except httpx2.TimeoutException:
            logger.info("webhook attempt timed out", extra=log)
            return SendResult(code=None, failure=DeliveryFailure.TIMEOUT)
        except httpx2.TransportError as error:
            # Refused or broken connection, or a response that is not HTTP: the receiver is not reachable as such.
            logger.info("webhook attempt failed to connect", extra={**log, "error": type(error).__name__})
            return SendResult(code=None, failure=DeliveryFailure.CONNECTION_ERROR)
        if response.is_success:
            return SendResult(code=response.status_code, failure=None)
        logger.info("webhook attempt refused by the receiver", extra={**log, "response_code": response.status_code})
        return SendResult(code=response.status_code, failure=DeliveryFailure.HTTP_STATUS)
