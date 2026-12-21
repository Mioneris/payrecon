"""The event feed: ``/v1/events``. The merchant reconciles by it, keeping its offset (D-0017, D-0018)."""

from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends

from kit.http.errors import error_responses
from kit.http.paging import offset_page_request
from kit.pagination import OffsetPageRequest
from paymock.application.use_cases.queries import ListEvents
from paymock.presentation.http.merchant import MERCHANT_ERRORS
from paymock.presentation.http.schemas import EventPageOut

router = APIRouter(prefix="/events", tags=["events"], route_class=DishkaRoute)


@router.get("", response_model=EventPageOut, responses=error_responses(*MERCHANT_ERRORS))
async def list_events(
    page: Annotated[OffsetPageRequest, Depends(offset_page_request)],
    list_events: FromDishka[ListEvents],
) -> EventPageOut:
    """Every event by ``seq``: the visible feed only grows at its end, so an offset once read stays in place."""
    return EventPageOut.of(await list_events(page))
