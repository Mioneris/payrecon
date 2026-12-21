"""The event feed: ``/v1/events``. The merchant reconciles by it, keeping its offset (D-0017, D-0018).

The panel sends an event once more by hand: ``POST /v1/events/{event_id}/redeliver`` (D-0026).
"""

import uuid
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends, status

from kit.http.errors import error_responses
from kit.http.paging import offset_page_request
from kit.pagination import OffsetPageRequest
from paymock.application.use_cases.deliveries import RedeliverEvent
from paymock.application.use_cases.queries import ListEvents
from paymock.domain.deliveries import RetrySchedule
from paymock.domain.errors import EventNotFoundError
from paymock.presentation.http.merchant import MERCHANT_ERRORS
from paymock.presentation.http.schemas import DeliveryOut, EventPageOut

router = APIRouter(prefix="/events", tags=["events"], route_class=DishkaRoute)


@router.get("", response_model=EventPageOut, responses=error_responses(*MERCHANT_ERRORS))
async def list_events(
    page: Annotated[OffsetPageRequest, Depends(offset_page_request)],
    list_events: FromDishka[ListEvents],
) -> EventPageOut:
    """Every event by ``seq``: the visible feed only grows at its end, so an offset once read stays in place."""
    return EventPageOut.of(await list_events(page))


@router.post(
    "/{event_id}/redeliver",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DeliveryOut,
    responses=error_responses(*MERCHANT_ERRORS, EventNotFoundError),
)
async def redeliver_event(
    event_id: uuid.UUID, redeliver: FromDishka[RedeliverEvent], schedule: FromDishka[RetrySchedule]
) -> DeliveryOut:
    """One more delivery of the event, past the fault rules: due now, with the usual retries. Each call adds one."""
    return DeliveryOut.of(await redeliver(event_id), max_attempts=schedule.max_attempts)
