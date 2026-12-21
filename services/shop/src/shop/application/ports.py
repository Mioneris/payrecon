"""Ports the use cases depend on; infrastructure implements them."""

import uuid
from typing import Protocol

from kit.authz import Scope
from kit.pagination import OffsetPageRequest
from shop.application.views import AccountView, CustomerView, IssuedToken, LedgerEntryView, OrderView, ProductView
from shop.domain.account import Account
from shop.domain.ledger import LedgerEntry
from shop.domain.order import Order
from shop.domain.product import Product


class ProductRepository(Protocol):
    """Write side's view of the catalog: the product an order is placed from, inside the unit of work."""

    async def get(self, product_id: uuid.UUID) -> Product | None: ...


class OrderRepository(Protocol):
    """Write side: whole aggregates, inside the unit of work. ``save`` takes only an order this repository loaded."""

    async def get(self, order_id: uuid.UUID, scope: Scope, *, for_update: bool = False) -> Order | None:
        """The order, if the scope sees it; ``for_update`` locks its row until the unit of work ends."""
        ...

    async def add(self, order: Order) -> None: ...

    async def save(self, order: Order) -> None: ...


class AccountRepository(Protocol):
    """Write side of balances. Lock order everywhere: the account first, then the order it pays."""

    async def get_for_customer(self, customer_id: uuid.UUID, *, for_update: bool = False) -> Account | None:
        """The customer's account; ``for_update`` locks its row until the unit of work ends."""
        ...

    async def save(self, account: Account) -> None: ...


class LedgerRepository(Protocol):
    """The ledger only grows: an entry is added, never changed or removed."""

    async def add(self, entry: LedgerEntry) -> None: ...

    async def add_if_absent(self, entry: LedgerEntry) -> bool:
        """Add a top-up credit unless one of the same top-up is stored; ``False`` — it is, nothing was written."""
        ...


class OrderQueries(Protocol):
    """Read side: what an actor may see, already shaped for the client. The scope is mandatory."""

    async def get(self, order_id: uuid.UUID, scope: Scope) -> OrderView | None: ...

    async def list(self, scope: Scope, page: OffsetPageRequest) -> list[OrderView]:
        """Newest first."""
        ...

    async def count(self, scope: Scope) -> int:
        """How many orders the scope sees: the size of the whole list."""
        ...


class ProductQueries(Protocol):
    async def list(self, page: OffsetPageRequest) -> list[ProductView]:
        """The catalog by id, ascending."""
        ...

    async def count(self) -> int: ...


class CustomerQueries(Protocol):
    async def get(self, customer_id: uuid.UUID) -> CustomerView | None: ...

    async def list(self, page: OffsetPageRequest) -> list[CustomerView]:
        """Every customer by id, ascending."""
        ...

    async def count(self) -> int: ...


class AccountQueries(Protocol):
    async def get_for_customer(self, customer_id: uuid.UUID) -> AccountView | None: ...


class LedgerQueries(Protocol):
    async def list(self, customer_id: uuid.UUID, page: OffsetPageRequest) -> list[LedgerEntryView]:
        """The entries of the customer's account, newest first; none when there is no account."""
        ...

    async def count(self, customer_id: uuid.UUID) -> int: ...


class AccessTokens(Protocol):
    def issue(self, customer_id: uuid.UUID) -> IssuedToken:
        """A token that authenticates as the customer."""
        ...
