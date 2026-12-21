"""The delivery journal of the panel: ``/v1/webhook-deliveries`` by the merchant's key (D-0025)."""

import uuid
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends, Query

from kit.http.errors import error_responses
from kit.http.paging import offset_page_request
from kit.pagination import OffsetPageRequest
from paymock.application.use_cases.faults import ListDeliveries
from paymock.domain.deliveries import RetrySchedule
from paymock.presentation.http.merchant import MERCHANT_ERRORS
from paymock.presentation.http.schemas import DeliveryPageOut

router = APIRouter(prefix="/webhook-deliveries", tags=["webhook-deliveries"], route_class=DishkaRoute)


@router.get("", response_model=DeliveryPageOut, responses=error_responses(*MERCHANT_ERRORS))
async def list_deliveries(
    page: Annotated[OffsetPageRequest, Depends(offset_page_request)],
    list_deliveries: FromDishka[ListDeliveries],
    schedule: FromDishka[RetrySchedule],
    payment_id: Annotated[uuid.UUID | None, Query()] = None,
) -> DeliveryPageOut:
    """Deliveries with their events, newest first; ``payment_id`` keeps those of one payment."""
    return DeliveryPageOut.of(await list_deliveries(page, payment_id), max_attempts=schedule.max_attempts)
