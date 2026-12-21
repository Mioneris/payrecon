"""The customer's orders: ``/v1/orders``. Thin: parse, call one use case, shape the answer."""

import uuid
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends, status

from kit.errors import BusyError
from kit.http.auth import AUTH_ERRORS
from kit.http.errors import error_responses
from kit.http.paging import page_request
from kit.pagination import InvalidCursorError, PageRequest
from shop.application.use_cases.commands import PayOrder, PlaceOrder
from shop.application.use_cases.queries import GetOrder, ListOrders
from shop.domain.errors import AccountNotFoundError, InsufficientFundsError, OrderNotFoundError, ProductNotFoundError
from shop.presentation.http.schemas import OrderOut, OrderPageOut, PlaceOrderIn

router = APIRouter(prefix="/orders", tags=["orders"], route_class=DishkaRoute)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderOut,
    responses=error_responses(*AUTH_ERRORS, ProductNotFoundError),
)
async def place_order(body: PlaceOrderIn, place: FromDishka[PlaceOrder]) -> OrderOut:
    return OrderOut.of(await place(body.product_id))


@router.get("", response_model=OrderPageOut, responses=error_responses(*AUTH_ERRORS, InvalidCursorError))
async def list_orders(
    page: Annotated[PageRequest, Depends(page_request)],
    list_orders: FromDishka[ListOrders],
) -> OrderPageOut:
    return OrderPageOut.of(await list_orders(page))


@router.get("/{order_id}", response_model=OrderOut, responses=error_responses(*AUTH_ERRORS, OrderNotFoundError))
async def get_order(order_id: uuid.UUID, get: FromDishka[GetOrder]) -> OrderOut:
    return OrderOut.of(await get(order_id))


@router.post(
    "/{order_id}/pay",
    response_model=OrderOut,
    responses=error_responses(
        *AUTH_ERRORS, AccountNotFoundError, OrderNotFoundError, InsufficientFundsError, BusyError
    ),
)
async def pay_order(order_id: uuid.UUID, pay: FromDishka[PayOrder]) -> OrderOut:
    """Pay the order from the balance. Paying a paid order again answers it as it is."""
    return OrderOut.of(await pay(order_id))
