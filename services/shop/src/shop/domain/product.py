"""Product of the catalog: what a customer orders and the price the order takes."""

import uuid
from dataclasses import dataclass

from kit.domain import Entity
from shop.domain.errors import PriceInvalidError
from shop.domain.money import Money


@dataclass(kw_only=True)
class Product(Entity[uuid.UUID]):
    """A catalog item. Nothing sells for free: the price is above zero, so every order placed from it costs money."""

    sku: str
    title: str
    price: Money

    def __post_init__(self) -> None:
        if self.price.amount <= 0:
            raise PriceInvalidError(extra={"price": str(self.price.amount)})
