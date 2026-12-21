"""Read side of the shop: views for the client, keyset pages by id.

The catalog and the customers go by id ascending, a customer's orders newest first (UUIDv7 ids are time-ordered).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kit.authz import Scope
from kit.pagination import CursorPage, PageRequest, page_from_rows
from shop.application.views import CustomerView, OrderView, ProductView
from shop.infrastructure.persistence.mapper import order_to_domain, product_to_domain
from shop.infrastructure.persistence.models import CustomerModel, OrderModel, ProductModel
from shop.infrastructure.persistence.visibility import visible


class SqlOrderQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, order_id: uuid.UUID, scope: Scope) -> OrderView | None:
        model = await self._session.scalar(select(OrderModel).where(OrderModel.id == order_id, visible(scope)))
        return OrderView.of(order_to_domain(model)) if model is not None else None

    async def list(self, scope: Scope, page: PageRequest) -> CursorPage[OrderView]:
        # Served by ix_orders_customer_id_id: WHERE customer_id = ? ORDER BY id DESC.
        statement = select(OrderModel).where(visible(scope)).order_by(OrderModel.id.desc()).limit(page.limit + 1)
        if page.after is not None:
            statement = statement.where(OrderModel.id < page.after)
        rows = list(await self._session.scalars(statement))
        model_page = page_from_rows(rows, page, lambda model: model.id)
        return CursorPage(
            items=[OrderView.of(order_to_domain(model)) for model in model_page.items],
            next_cursor=model_page.next_cursor,
        )


class SqlProductQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, page: PageRequest) -> CursorPage[ProductView]:
        statement = select(ProductModel).order_by(ProductModel.id).limit(page.limit + 1)
        if page.after is not None:
            statement = statement.where(ProductModel.id > page.after)
        rows = list(await self._session.scalars(statement))
        model_page = page_from_rows(rows, page, lambda model: model.id)
        return CursorPage(
            items=[ProductView.of(product_to_domain(model)) for model in model_page.items],
            next_cursor=model_page.next_cursor,
        )


class SqlCustomerQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, customer_id: uuid.UUID) -> CustomerView | None:
        row = (
            await self._session.execute(
                select(CustomerModel.id, CustomerModel.name).where(CustomerModel.id == customer_id)
            )
        ).one_or_none()
        return CustomerView(id=row.id, name=row.name) if row is not None else None

    async def list(self, page: PageRequest) -> CursorPage[CustomerView]:
        statement = select(CustomerModel.id, CustomerModel.name).order_by(CustomerModel.id).limit(page.limit + 1)
        if page.after is not None:
            statement = statement.where(CustomerModel.id > page.after)
        rows = [CustomerView(id=row.id, name=row.name) for row in await self._session.execute(statement)]
        return page_from_rows(rows, page, lambda view: view.id)
