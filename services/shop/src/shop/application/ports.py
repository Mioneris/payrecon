"""Ports the use cases depend on; infrastructure implements them."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from kit.authz import Scope
from kit.pagination import OffsetPageRequest
from shop.application.views import (
    AccountView,
    CustomerView,
    IssuedToken,
    LedgerEntryView,
    OrderView,
    ProductView,
    ReconciliationItemView,
    ReconciliationRunView,
    TopUpView,
    WebhookOutcome,
)
from shop.domain.account import Account
from shop.domain.ledger import LedgerEntry
from shop.domain.money import Money
from shop.domain.order import Order
from shop.domain.product import Product
from shop.domain.reconciliation import ReconciliationAction, ReconciliationRun
from shop.domain.top_up import TopUp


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


class TopUpRepository(Protocol):
    """Write side of top-ups. ``save`` takes only a top-up this repository loaded or added.

    Lock order where both are taken: the account first, then the top-up it is credited to.
    """

    async def add_if_absent(self, top_up: TopUp) -> bool:
        """Add the top-up unless its customer's key made one; ``False`` — it did, nothing was written."""
        ...

    async def get_by_key(self, customer_id: uuid.UUID, idempotency_key: str) -> TopUp | None: ...

    async def get(self, top_up_id: uuid.UUID, *, for_update: bool = False) -> TopUp | None:
        """The top-up, anyone's: the caller decides whose it may be; ``for_update`` locks its row."""
        ...

    async def save(self, top_up: TopUp) -> None: ...


class TopUpQueries(Protocol):
    """Read side: the owner's top-ups only."""

    async def get(self, top_up_id: uuid.UUID, customer_id: uuid.UUID) -> TopUpView | None: ...

    async def list(self, customer_id: uuid.UUID, page: OffsetPageRequest) -> list[TopUpView]:
        """Newest first."""
        ...

    async def count(self, customer_id: uuid.UUID) -> int: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class WebhookJournalEntry:
    """One request of the webhook as the journal keeps it; ids are empty where the request proved none."""

    id: uuid.UUID
    event_id: uuid.UUID | None
    payment_id: uuid.UUID | None
    type: str | None
    signature_ok: bool
    outcome: WebhookOutcome
    received_at: datetime


class WebhookJournal(Protocol):
    """Append-only: a row per request (D-0030)."""

    async def add(self, entry: WebhookJournalEntry) -> None: ...


class ReconciliationRunRepository(Protocol):
    """Write side of runs. ``save`` takes only a run this repository loaded or added.

    Lock order everywhere: the cursor first, then a run.
    """

    async def add(self, run: ReconciliationRun) -> None: ...

    async def get(self, run_id: uuid.UUID, *, for_update: bool = False) -> ReconciliationRun | None: ...

    async def get_running(self, *, for_update: bool = False) -> ReconciliationRun | None:
        """The one live run, if any; ``for_update`` locks its row until the unit of work ends."""
        ...

    async def save(self, run: ReconciliationRun) -> None: ...


class ReconciliationCursor(Protocol):
    """The position in the operator's feed the next run reads from (D-0017): one per shop."""

    async def lock(self) -> int:
        """The position, its row locked until the unit of work ends; a shop that never ran stands at 0."""
        ...

    async def move(self, position: int, *, now: datetime) -> None:
        """Set the position; only after ``lock`` in the same unit of work."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class ReconciliationItemEntry:
    """What a run did with one event; ``top_up_id`` is empty when the event names no top-up of the shop."""

    id: uuid.UUID
    run_id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    operator_payment_id: uuid.UUID
    top_up_id: uuid.UUID | None
    amount: Decimal
    action: ReconciliationAction
    created_at: datetime


class ReconciliationItems(Protocol):
    """Append-only: a row per event a run settled, on the unit of work of that event."""

    async def add(self, item: ReconciliationItemEntry) -> None: ...


class ReconciliationQueries(Protocol):
    """Read side of the panel: every run of the shop, newest first; a run's items in the order they were written."""

    async def list_runs(self, page: OffsetPageRequest) -> list[ReconciliationRunView]: ...

    async def count_runs(self) -> int: ...

    async def get_run(self, run_id: uuid.UUID) -> ReconciliationRunView | None: ...

    async def list_items(
        self, run_id: uuid.UUID, action: ReconciliationAction | None, page: OffsetPageRequest
    ) -> list[ReconciliationItemView]: ...

    async def count_items(self, run_id: uuid.UUID, action: ReconciliationAction | None) -> int: ...


class PanelAccess(Protocol):
    """Whether the caller is the shop's panel (D-0033): its key, not a customer's token."""

    async def check(self) -> None:
        """Nothing when it is; ``PanelKeyMissingError`` or ``PanelKeyInvalidError`` otherwise."""
        ...


class InboxMarks(Protocol):
    """Technical marks of applied events: kept for the retention, then deleted (D-0030)."""

    async def purge(self, *, older_than: timedelta, batch: int) -> int:
        """Delete up to ``batch`` marks older than ``older_than``; the count deleted."""
        ...


class PaymentOutcome(StrEnum):
    """How the operator's payment ended, as an event reports it."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class OperatorPayment:
    """The operator's payment as the shop needs it; ``client_secret`` goes to the browser and is never stored."""

    id: uuid.UUID
    client_secret: str
    status: str


@dataclass(frozen=True, slots=True, kw_only=True)
class OperatorEvent:
    """A signed event of the operator about one payment.

    ``type`` is the operator's raw name, kept for the journal; ``outcome`` is what it means, ``None`` for a type the
    shop does not know. ``amount`` and ``currency`` are raw too: the top-up decides whether they are its own.
    """

    event_id: uuid.UUID
    type: str
    outcome: PaymentOutcome | None
    payment_id: uuid.UUID
    merchant_reference: str
    amount: Decimal
    currency: str


@dataclass(frozen=True, slots=True, kw_only=True)
class FeedEvent:
    """An event of the operator's feed and the moment the operator wrote it."""

    event: OperatorEvent
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class FeedPage:
    """A stretch of the operator's feed in its order (D-0017); ``total`` is the length of the whole feed now."""

    items: list[FeedEvent]
    total: int


class OperatorRejectedError(Exception):
    """The operator refused the request itself (a 4xx other than 429): repeating it will not help.

    Not an ``AppError``: the use case decides what it becomes — the top-up fails, the client gets it as an answer.
    """

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"operator refused the request with {status_code}")


class PaymentOperator(Protocol):
    """The payment operator, in the shape of payment intents and events (D-0009).

    ``create_payment``, ``get_payment`` and ``list_events`` raise ``OperatorUnavailableError`` when the operator cannot
    answer now and ``OperatorRejectedError`` when it refuses.
    """

    async def create_payment(self, *, idempotency_key: str, merchant_reference: str, amount: Money) -> OperatorPayment:
        """Create the payment once per key: a repeat answers the same payment."""
        ...

    async def get_payment(self, payment_id: uuid.UUID) -> OperatorPayment: ...

    async def list_events(self, *, offset: int, limit: int) -> FeedPage:
        """Up to ``limit`` events of the feed from position ``offset``; a type the shop does not know has no outcome."""
        ...

    def parse_event(self, body: bytes, signature: str | None) -> OperatorEvent | None:
        """The event of a signed request body; ``None`` — signed, but not an event.

        ``WebhookSignatureInvalidError`` when the signature does not prove the body is the operator's: it is checked
        over the raw bytes before anything is parsed.
        """
        ...
