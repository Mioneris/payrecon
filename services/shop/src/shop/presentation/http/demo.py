"""Demo sign-in: ``/v1/demo``. Public — this is where a client gets its token (D-0005)."""

from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends

from kit.http.errors import error_responses
from kit.http.paging import page_request
from kit.pagination import InvalidCursorError, PageRequest
from shop.application.use_cases.commands import DemoLogin
from shop.application.use_cases.queries import ListDemoCustomers
from shop.domain.errors import CustomerNotFoundError
from shop.presentation.http.schemas import AccessTokenOut, CustomerPageOut, DemoLoginIn

router = APIRouter(prefix="/demo", tags=["demo"], route_class=DishkaRoute)


@router.get("/customers", response_model=CustomerPageOut, responses=error_responses(InvalidCursorError))
async def list_demo_customers(
    page: Annotated[PageRequest, Depends(page_request)],
    list_customers: FromDishka[ListDemoCustomers],
) -> CustomerPageOut:
    return CustomerPageOut.of(await list_customers(page))


@router.post("/login", response_model=AccessTokenOut, responses=error_responses(CustomerNotFoundError))
async def demo_login(body: DemoLoginIn, login: FromDishka[DemoLogin]) -> AccessTokenOut:
    return AccessTokenOut.of(await login(body.customer_id))
