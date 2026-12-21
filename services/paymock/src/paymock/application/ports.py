"""Ports the use cases depend on; infrastructure implements them."""

import uuid
from collections.abc import Sequence
from typing import Protocol

from kit.domain import DomainEvent
from kit.pagination import OffsetPageRequest
from paymock.application.views import EventView, Merchant, PaymentView
from paymock.domain.payment import Payment


class CurrentMerchant(Protocol):
    """Port: the merchant of the current server call, by its API key.

    Resolved lazily, before the unit of work, like ``CurrentPrincipal``: a bad key costs no database round trip.
    """

    async def get(self) -> Merchant: ...


class ClientSecrets(Protocol):
    def new(self) -> str:
        """An unguessable secret of one payment: the browser confirms with it."""
        ...


class PaymentRepository(Protocol):
    """Write side: whole aggregates, inside the unit of work. ``save`` takes only a payment this repository loaded."""

    async def add_if_absent(self, payment: Payment) -> bool:
        """Add a payment unless its merchant's key created one; ``False`` — it did, nothing was written."""
        ...

    async def get_by_idempotency_key(self, merchant_id: uuid.UUID, idempotency_key: str) -> Payment | None: ...

    async def get(self, payment_id: uuid.UUID, *, for_update: bool = False) -> Payment | None:
        """The payment; ``for_update`` locks its row until the unit of work ends."""
        ...

    async def save(self, payment: Payment) -> None: ...


class EventLog(Protocol):
    """The event feed only grows: an event is appended, never changed or removed."""

    async def append(self, events: Sequence[DomainEvent]) -> None:
        """Append in order; the last write of the unit of work — it holds the feed until the commit."""
        ...


class PaymentQueries(Protocol):
    async def get(self, payment_id: uuid.UUID, merchant_id: uuid.UUID) -> PaymentView | None:
        """The merchant's payment; someone else's reads as missing."""
        ...


class EventQueries(Protocol):
    async def list(self, page: OffsetPageRequest) -> list[EventView]:
        """The feed by ``seq``, ascending."""
        ...

    async def count(self) -> int: ...
