"""Reads for the calling merchant.

A feed page is two statements without a unit of work: the window and the total. The feed only grows by a prefix, so
the total may run ahead of the window by what committed in between — never behind it (D-0018).
"""

import uuid

from kit.pagination import OffsetPage, OffsetPageRequest, offset_page
from paymock.application.ports import CurrentMerchant, EventQueries, PaymentQueries
from paymock.application.views import EventView, PaymentView
from paymock.domain.errors import PaymentNotFoundError


class GetPayment:
    """Someone else's payment is as missing as one that does not exist."""

    def __init__(self, queries: PaymentQueries, merchant: CurrentMerchant) -> None:
        self._queries = queries
        self._merchant = merchant

    async def __call__(self, payment_id: uuid.UUID) -> PaymentView:
        merchant = await self._merchant.get()
        view = await self._queries.get(payment_id, merchant.id)
        if view is None:
            raise PaymentNotFoundError(extra={"payment_id": str(payment_id)})
        return view


class ListEvents:
    """The whole feed: the operator has one merchant (B14), so every event is the caller's."""

    def __init__(self, queries: EventQueries, merchant: CurrentMerchant) -> None:
        self._queries = queries
        self._merchant = merchant

    async def __call__(self, page: OffsetPageRequest) -> OffsetPage[EventView]:
        await self._merchant.get()
        return offset_page(await self._queries.list(page), await self._queries.count(), page)
