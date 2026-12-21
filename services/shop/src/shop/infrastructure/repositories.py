"""Write side: the catalog product an order is placed from, and the orders themselves."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shop.domain.order import Order
from shop.domain.product import Product
from shop.infrastructure.persistence.mapper import order_to_model, product_to_domain
from shop.infrastructure.persistence.models import ProductModel


class SqlProductRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, product_id: uuid.UUID) -> Product | None:
        # No lock: the catalog is a seed nothing changes, so the price read is the price the order keeps.
        model = await self._session.scalar(select(ProductModel).where(ProductModel.id == product_id))
        return product_to_domain(model) if model is not None else None


class SqlOrderRepository:
    """One per unit of work. Orders are only added: nothing changes an order until paying arrives."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, order: Order) -> None:
        self._session.add(order_to_model(order))
