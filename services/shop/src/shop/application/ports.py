"""Ports the use cases depend on; infrastructure implements them."""

import uuid
from typing import Protocol

from kit.authz import Scope
from kit.pagination import CursorPage, PageRequest
from shop.application.views import CustomerView, IssuedToken, OrderView, ProductView
from shop.domain.order import Order
from shop.domain.product import Product


class ProductRepository(Protocol):
    """Write side's view of the catalog: the product an order is placed from, inside the unit of work."""

    async def get(self, product_id: uuid.UUID) -> Product | None: ...


class OrderRepository(Protocol):
    """Write side: whole aggregates, inside the unit of work. Orders are only added until paying arrives."""

    async def add(self, order: Order) -> None: ...


class OrderQueries(Protocol):
    """Read side: what an actor may see, already shaped for the client. The scope is mandatory."""

    async def get(self, order_id: uuid.UUID, scope: Scope) -> OrderView | None: ...

    async def list(self, scope: Scope, page: PageRequest) -> CursorPage[OrderView]:
        """Newest first."""
        ...


class ProductQueries(Protocol):
    async def list(self, page: PageRequest) -> CursorPage[ProductView]:
        """The catalog by id, ascending."""
        ...


class CustomerQueries(Protocol):
    async def get(self, customer_id: uuid.UUID) -> CustomerView | None: ...

    async def list(self, page: PageRequest) -> CursorPage[CustomerView]:
        """Every customer by id, ascending."""
        ...


class AccessTokens(Protocol):
    def issue(self, customer_id: uuid.UUID) -> IssuedToken:
        """A token that authenticates as the customer."""
        ...
