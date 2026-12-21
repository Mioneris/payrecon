"""The customer's top-ups: ``/v1/top-ups``. Thin: parse, call one use case, shape the answer."""

import uuid
from decimal import Decimal
from typing import Annotated, Final

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends, Header, Response, status

from kit.errors import BusyError
from kit.http.auth import AUTH_ERRORS
from kit.http.errors import error_responses
from kit.http.paging import offset_page_request
from kit.pagination import OffsetPageRequest
from shop.application.use_cases.commands import CreateTopUp
from shop.application.use_cases.queries import GetTopUp, ListTopUps
from shop.domain.errors import (
    IdempotencyKeyReusedError,
    OperatorUnavailableError,
    TopUpAmountOutOfRangeError,
    TopUpNotFoundError,
)
from shop.presentation.http.schemas import IDEMPOTENCY_KEY_PATTERN, TopUpCreatedOut, TopUpIn, TopUpOut, TopUpPageOut

router = APIRouter(prefix="/top-ups", tags=["top-ups"], route_class=DishkaRoute)

# Set on a create the key had already made: the answer is that top-up as it is now, nothing new was written.
REPLAYED_HEADER: Final = "Idempotent-Replayed"


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=TopUpCreatedOut,
    responses=error_responses(
        *AUTH_ERRORS, TopUpAmountOutOfRangeError, IdempotencyKeyReusedError, OperatorUnavailableError, BusyError
    ),
)
async def create_top_up(
    body: TopUpIn,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", pattern=IDEMPOTENCY_KEY_PATTERN)],
    response: Response,
    create: FromDishka[CreateTopUp],
) -> TopUpCreatedOut:
    """Start a top-up once per ``Idempotency-Key``: a repeat with the same sum answers the same top-up and payment.

    The browser confirms the payment at the operator with ``payment_id`` and ``client_secret``; the balance grows
    when the operator's webhook reports it paid. ``operator_unavailable`` (503) is safe to repeat with the same key.
    """
    created = await create(amount=Decimal(body.amount), idempotency_key=idempotency_key)
    if created.replayed:
        response.headers[REPLAYED_HEADER] = "true"
    return TopUpCreatedOut.of_created(created)


@router.get("", response_model=TopUpPageOut, responses=error_responses(*AUTH_ERRORS))
async def list_top_ups(
    page: Annotated[OffsetPageRequest, Depends(offset_page_request)],
    list_top_ups: FromDishka[ListTopUps],
) -> TopUpPageOut:
    """The customer's own top-ups, newest first."""
    return TopUpPageOut.of(await list_top_ups(page))


@router.get("/{top_up_id}", response_model=TopUpOut, responses=error_responses(*AUTH_ERRORS, TopUpNotFoundError))
async def get_top_up(top_up_id: uuid.UUID, get: FromDishka[GetTopUp]) -> TopUpOut:
    return TopUpOut.of(await get(top_up_id))
