"""The customer's own account: ``/v1/account``. Thin: parse, call one use case, shape the answer."""

from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends

from kit.http.auth import AUTH_ERRORS
from kit.http.errors import error_responses
from kit.http.paging import page_request
from kit.pagination import InvalidCursorError, PageRequest
from shop.application.use_cases.queries import GetAccount, ListLedgerEntries
from shop.domain.errors import AccountNotFoundError
from shop.presentation.http.schemas import AccountOut, LedgerEntryPageOut

router = APIRouter(prefix="/account", tags=["account"], route_class=DishkaRoute)


@router.get("", response_model=AccountOut, responses=error_responses(*AUTH_ERRORS, AccountNotFoundError))
async def get_account(get: FromDishka[GetAccount]) -> AccountOut:
    return AccountOut.of(await get())


@router.get("/ledger", response_model=LedgerEntryPageOut, responses=error_responses(*AUTH_ERRORS, InvalidCursorError))
async def list_ledger_entries(
    page: Annotated[PageRequest, Depends(page_request)],
    list_entries: FromDishka[ListLedgerEntries],
) -> LedgerEntryPageOut:
    return LedgerEntryPageOut.of(await list_entries(page))
