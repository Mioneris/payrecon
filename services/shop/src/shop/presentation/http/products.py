"""The catalog: ``/v1/products``. Public, read only — the catalog is a seed."""

from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends

from kit.http.errors import error_responses
from kit.http.paging import page_request
from kit.pagination import InvalidCursorError, PageRequest
from shop.application.use_cases.queries import ListProducts
from shop.presentation.http.schemas import ProductPageOut

router = APIRouter(prefix="/products", tags=["products"], route_class=DishkaRoute)


@router.get("", response_model=ProductPageOut, responses=error_responses(InvalidCursorError))
async def list_products(
    page: Annotated[PageRequest, Depends(page_request)],
    list_products: FromDishka[ListProducts],
) -> ProductPageOut:
    return ProductPageOut.of(await list_products(page))
