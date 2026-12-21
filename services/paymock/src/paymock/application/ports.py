"""Ports the use cases depend on; infrastructure implements them."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from kit.domain import DomainEvent
from kit.pagination import OffsetPageRequest
from paymock.application.views import ClaimedDelivery, DeliveryView, EventView, FaultRuleView, Merchant, PaymentView
from paymock.domain.deliveries import DeliveryFailure, WebhookDelivery
from paymock.domain.events import EventType
from paymock.domain.faults import FaultRule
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

    async def overdue(self, now: datetime, limit: int) -> list[uuid.UUID]:
        """Unpaid payments whose deadline is ``now`` or earlier, the oldest deadline first."""
        ...


class EventQueries(Protocol):
    async def list(self, page: OffsetPageRequest) -> list[EventView]:
        """The feed by ``seq``, ascending."""
        ...

    async def count(self) -> int: ...

    async def get(self, event_id: uuid.UUID) -> EventView | None: ...


class FaultRuleRepository(Protocol):
    """Write side of the panel's rules. ``save`` takes only a rule this repository loaded."""

    async def add(self, rule: FaultRule) -> None: ...

    async def get(self, rule_id: uuid.UUID, *, for_update: bool = False) -> FaultRule | None:
        """A live rule; a deleted one reads as missing."""
        ...

    async def matching(self, event_type: EventType, payment_id: uuid.UUID) -> FaultRule | None:
        """The rule that applies to an event (the domain's ``pick``), locked until the unit of work ends."""
        ...

    async def save(self, rule: FaultRule) -> None: ...


class DeliveryRepository(Protocol):
    """Write side of webhook deliveries. ``save`` takes only a delivery this repository loaded."""

    async def add(self, delivery: WebhookDelivery) -> None: ...

    async def get(self, delivery_id: uuid.UUID, *, for_update: bool = False) -> WebhookDelivery | None: ...

    async def save(self, delivery: WebhookDelivery) -> None: ...

    async def claim_due(self, *, now: datetime, lease_until: datetime, limit: int) -> list[ClaimedDelivery]:
        """Lease due ``scheduled`` deliveries: none of them is due again before ``lease_until``."""
        ...


class DeliveryQueue(Protocol):
    """Hands a leased delivery to a worker. Called after the commit of the lease, never inside a transaction."""

    async def enqueue(self, *, delivery_id: uuid.UUID, attempt: int, claimed_at: datetime) -> None: ...


@dataclass(frozen=True, slots=True)
class SendResult:
    """Outcome of one HTTP attempt: a 2xx code, or the failure with the code when there was a response."""

    code: int | None
    failure: DeliveryFailure | None


class WebhookSender(Protocol):
    async def send(self, event: EventView) -> SendResult:
        """POST the signed event to the merchant. A failed attempt is a result, not an exception."""
        ...


class FaultRuleQueries(Protocol):
    async def list(self, page: OffsetPageRequest) -> list[FaultRuleView]:
        """Live rules, newest first."""
        ...

    async def count(self) -> int: ...


class DeliveryQueries(Protocol):
    async def list(self, page: OffsetPageRequest, payment_id: uuid.UUID | None) -> list[DeliveryView]:
        """Deliveries with their events, newest first; of one payment when ``payment_id`` is given."""
        ...

    async def count(self, payment_id: uuid.UUID | None) -> int: ...
