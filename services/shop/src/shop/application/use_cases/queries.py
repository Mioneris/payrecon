"""Reads. Visibility is a ``Scope`` handed to the query port, so the filter is part of the SQL, not a check after it.

A list page is two statements without a unit of work: the window and the total. Under concurrent writes they may
disagree by a row — fine for a screen (D-0018).
"""

import uuid

from kit.authz import CurrentPrincipal, Scope
from kit.pagination import OffsetPage, OffsetPageRequest, offset_page
from shop.application.ports import (
    AccountQueries,
    CustomerQueries,
    LedgerQueries,
    OrderQueries,
    ProductQueries,
    TopUpQueries,
)
from shop.application.views import AccountView, CustomerView, LedgerEntryView, OrderView, ProductView, TopUpView
from shop.domain.errors import AccountNotFoundError, OrderNotFoundError, TopUpNotFoundError


class ListDemoCustomers:
    """Public: whom the demo sign-in can act as."""

    def __init__(self, customers: CustomerQueries) -> None:
        self._customers = customers

    async def __call__(self, page: OffsetPageRequest) -> OffsetPage[CustomerView]:
        return offset_page(await self._customers.list(page), await self._customers.count(), page)


class ListProducts:
    """Public: the catalog."""

    def __init__(self, products: ProductQueries) -> None:
        self._products = products

    async def __call__(self, page: OffsetPageRequest) -> OffsetPage[ProductView]:
        return offset_page(await self._products.list(page), await self._products.count(), page)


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

    async def __call__(self, page: OffsetPageRequest) -> OffsetPage[OrderView]:
        actor = await self._principal.get()
        scope = Scope.owned_by(actor.user_id)
        return offset_page(await self._queries.list(scope, page), await self._queries.count(scope), page)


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

    async def __call__(self, page: OffsetPageRequest) -> OffsetPage[LedgerEntryView]:
        actor = await self._principal.get()
        return offset_page(
            await self._queries.list(actor.user_id, page), await self._queries.count(actor.user_id), page
        )


class GetTopUp:
    """The actor's own top-up; someone else's is as missing as one that does not exist."""

    def __init__(self, queries: TopUpQueries, principal: CurrentPrincipal) -> None:
        self._queries = queries
        self._principal = principal

    async def __call__(self, top_up_id: uuid.UUID) -> TopUpView:
        actor = await self._principal.get()
        view = await self._queries.get(top_up_id, actor.user_id)
        if view is None:
            raise TopUpNotFoundError(extra={"top_up_id": str(top_up_id)})
        return view


class ListTopUps:
    """The actor's own top-ups, newest first."""

    def __init__(self, queries: TopUpQueries, principal: CurrentPrincipal) -> None:
        self._queries = queries
        self._principal = principal

    async def __call__(self, page: OffsetPageRequest) -> OffsetPage[TopUpView]:
        actor = await self._principal.get()
        return offset_page(
            await self._queries.list(actor.user_id, page), await self._queries.count(actor.user_id), page
        )
