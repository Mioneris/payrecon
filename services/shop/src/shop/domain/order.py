"""Order aggregate: one product bought by one customer, at the price of the catalog when it was placed."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Self

from kit.domain import AggregateRoot
from shop.domain.money import Money
from shop.domain.product import Product


class OrderStatus(StrEnum):
    UNPAID = "unpaid"
    PAID = "paid"


@dataclass(kw_only=True)
class Order(AggregateRoot[uuid.UUID]):
    """A customer's order. Placed unpaid; paying it (``unpaid`` -> ``paid``) comes with the balance.

    The amount is the product's price taken when the order is placed: the client never names it. ``now`` comes from
    the caller (the ``Clock`` port in the use case), so the aggregate never reads the system clock.
    """

    customer_id: uuid.UUID
    product_id: uuid.UUID
    amount: Money
    created_at: datetime
    status: OrderStatus = OrderStatus.UNPAID
    paid_at: datetime | None = None

    @classmethod
    def place(cls, *, order_id: uuid.UUID, customer_id: uuid.UUID, product: Product, now: datetime) -> Self:
        return cls(
            id=order_id,
            customer_id=customer_id,
            product_id=product.id,
            amount=product.price,
            created_at=now,
        )
