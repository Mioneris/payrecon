"""Reads. Visibility is a ``Scope`` handed to the query port, so the filter is part of the SQL, not a check after it."""

import uuid

from kit.authz import CurrentPrincipal, Scope
from kit.pagination import CursorPage, PageRequest
from shop.application.ports import AccountQueries, CustomerQueries, LedgerQueries, OrderQueries, ProductQueries
from shop.application.views import AccountView, CustomerView, LedgerEntryView, OrderView, ProductView
from shop.domain.errors import AccountNotFoundError, OrderNotFoundError


class ListDemoCustomers:
    """Public: whom the demo sign-in can act as."""

    def __init__(self, customers: CustomerQueries) -> None:
        self._customers = customers

    async def __call__(self, page: PageRequest) -> CursorPage[CustomerView]:
        return await self._customers.list(page)


class ListProducts:
    """Public: the catalog."""

    def __init__(self, products: ProductQueries) -> None:
        self._products = products

    async def __call__(self, page: PageRequest) -> CursorPage[ProductView]:
        return await self._products.list(page)


class GetOrder:
    """Someone else's order is as missing as one that does not exist."""

    def __init__(self, queries: OrderQueries, principal: CurrentPrincipal) -> None:
        self._queries = queries
        self._principal = principal

    async def __call__(self, order_id: uuid.UUID) -> OrderView:
        actor = await self._principal.get()
        view = await self._queries.get(order_id, Scope.owned_by(actor.user_id))
        if view is None:
            raise OrderNotFoundError(extra={"order_id": str(order_id)})
        return view


class ListOrders:
    def __init__(self, queries: OrderQueries, principal: CurrentPrincipal) -> None:
        self._queries = queries
        self._principal = principal

    async def __call__(self, page: PageRequest) -> CursorPage[OrderView]:
        actor = await self._principal.get()
        return await self._queries.list(Scope.owned_by(actor.user_id), page)


class GetAccount:
    """The actor's own account: it is found by the actor, so there is no one else's to hide."""

    def __init__(self, queries: AccountQueries, principal: CurrentPrincipal) -> None:
        self._queries = queries
        self._principal = principal

    async def __call__(self) -> AccountView:
        actor = await self._principal.get()
        view = await self._queries.get_for_customer(actor.user_id)
        if view is None:
            raise AccountNotFoundError(extra={"customer_id": str(actor.user_id)})
        return view


class ListLedgerEntries:
    """The actor's own entries, newest first; no account reads as no entries."""

    def __init__(self, queries: LedgerQueries, principal: CurrentPrincipal) -> None:
        self._queries = queries
        self._principal = principal

    async def __call__(self, page: PageRequest) -> CursorPage[LedgerEntryView]:
        actor = await self._principal.get()
        return await self._queries.list(actor.user_id, page)
