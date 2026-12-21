"""Payments: ``/v1/payments``. The merchant creates and reads by its key; the browser confirms by the client secret.

Thin: parse, call one use case, shape the answer.
"""

import uuid
from decimal import Decimal
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Header, Response, status

from kit.errors import BusyError
from kit.http.errors import error_responses
from paymock.application.use_cases.commands import ConfirmPayment, CreatePayment
from paymock.application.use_cases.queries import GetPayment
from paymock.domain.errors import (
    AmountInvalidError,
    CardNotSupportedError,
    IdempotencyKeyReusedError,
    PaymentExpiredError,
    PaymentNotFoundError,
    PaymentStatusConflictError,
)
from paymock.presentation.http.merchant import MERCHANT_ERRORS
from paymock.presentation.http.schemas import (
    IDEMPOTENCY_KEY_PATTERN,
    ConfirmPaymentIn,
    CreatePaymentIn,
    PaymentOut,
    PublicPaymentOut,
)

router = APIRouter(prefix="/payments", tags=["payments"], route_class=DishkaRoute)

# Set on a create the key had already made: the answer is that payment as it is now, nothing was written.
REPLAYED_HEADER = "Idempotent-Replayed"


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=PaymentOut,
    responses=error_responses(*MERCHANT_ERRORS, AmountInvalidError, IdempotencyKeyReusedError),
)
async def create_payment(
    body: CreatePaymentIn,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", pattern=IDEMPOTENCY_KEY_PATTERN)],
    response: Response,
    create: FromDishka[CreatePayment],
) -> PaymentOut:
    """Create a payment once per ``Idempotency-Key``: a repeat with the same parameters answers the same payment."""
    created = await create(
        amount=Decimal(body.amount), merchant_reference=body.merchant_reference, idempotency_key=idempotency_key
    )
    if created.replayed:
        response.headers[REPLAYED_HEADER] = "true"
    return PaymentOut.of(created.payment)


@router.get(
    "/{payment_id}", response_model=PaymentOut, responses=error_responses(*MERCHANT_ERRORS, PaymentNotFoundError)
)
async def get_payment(payment_id: uuid.UUID, get: FromDishka[GetPayment]) -> PaymentOut:
    return PaymentOut.of(await get(payment_id))


@router.post(
    "/{payment_id}/confirm",
    response_model=PublicPaymentOut,
    responses=error_responses(
        PaymentNotFoundError, PaymentStatusConflictError, PaymentExpiredError, CardNotSupportedError, BusyError
    ),
)
async def confirm_payment(
    payment_id: uuid.UUID, body: ConfirmPaymentIn, confirm: FromDishka[ConfirmPayment]
) -> PublicPaymentOut:
    """Public, no key: the browser pays with a test card. A declined card is an answer (``failed``), not an error."""
    paid = await confirm(payment_id=payment_id, client_secret=body.client_secret, card_number=body.card.number)
    return PublicPaymentOut.of(paid)
