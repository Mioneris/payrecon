"""The payment operator's webhook: ``/v1/webhooks/operator``. No Bearer: the signature over the raw body is the proof.

The body is not parsed by a schema here: the signature is checked over the bytes as they came, before anything reads
them. OpenAPI still describes the body (``OPERATOR_EVENT_SCHEMA``).
"""

from typing import Annotated, Final

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Header, Request

from kit.errors import BusyError
from kit.http.errors import error_responses
from shop.application.use_cases.commands import ReceiveOperatorWebhook
from shop.domain.errors import WebhookSignatureInvalidError
from shop.presentation.http.schemas import OPERATOR_EVENT_SCHEMA, WebhookAckOut

router = APIRouter(prefix="/webhooks", tags=["webhooks"], route_class=DishkaRoute)

SIGNATURE_HEADER: Final = "Paymock-Signature"


@router.post(
    "/operator",
    response_model=WebhookAckOut,
    responses=error_responses(WebhookSignatureInvalidError, BusyError),
    openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {"schema": OPERATOR_EVENT_SCHEMA}}}
    },
)
async def receive_operator_webhook(
    request: Request,
    receive: FromDishka[ReceiveOperatorWebhook],
    # Optional on purpose: a missing signature is the shop's 400 ``webhook_signature_invalid``, not a 422 of the form.
    signature: Annotated[str | None, Header(alias=SIGNATURE_HEADER)] = None,
) -> WebhookAckOut:
    """Take one event of the operator.

    200 with the outcome whenever the signature holds — ``applied``, ``duplicate``, ``late`` or ``rejected``: the
    operator must not send it again. 400 ``webhook_signature_invalid`` when it does not.
    """
    ack = await receive(await request.body(), signature)
    return WebhookAckOut(outcome=ack.outcome)
