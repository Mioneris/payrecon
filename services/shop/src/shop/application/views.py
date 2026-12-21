"""What clients read: plain data, built from the domain or straight from the read side."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self

from shop.domain.ledger import LedgerEntry, LedgerEntryKind
from shop.domain.money import CURRENCY
from shop.domain.order import Order, OrderStatus
from shop.domain.product import Product
from shop.domain.reconciliation import (
    ReconciliationAction,
    ReconciliationFailure,
    ReconciliationRun,
    ReconciliationStatus,
    ReconciliationTrigger,
)
from shop.domain.top_up import CreditedVia, TopUp, TopUpStatus


@dataclass(frozen=True, slots=True)
class CustomerView:
    id: uuid.UUID
    name: str


@dataclass(frozen=True, slots=True)
class ProductView:
    id: uuid.UUID
    sku: str
    title: str
    price: Decimal

    @classmethod
    def of(cls, product: Product) -> Self:
        return cls(id=product.id, sku=product.sku, title=product.title, price=product.price.amount)


@dataclass(frozen=True, slots=True)
class OrderView:
    id: uuid.UUID
    product_id: uuid.UUID
    amount: Decimal
    status: OrderStatus
    created_at: datetime
    paid_at: datetime | None

    @classmethod
    def of(cls, order: Order) -> Self:
        return cls(
            id=order.id,
            product_id=order.product_id,
            amount=order.amount.amount,
            status=order.status,
            created_at=order.created_at,
            paid_at=order.paid_at,
        )


@dataclass(frozen=True, slots=True)
class AccountView:
    balance: Decimal
    currency: str = CURRENCY


@dataclass(frozen=True, slots=True)
class LedgerEntryView:
    """``amount`` is signed: a debit is negative (D-0015)."""

    id: uuid.UUID
    kind: LedgerEntryKind
    amount: Decimal
    balance_after: Decimal
    order_id: uuid.UUID | None
    top_up_id: uuid.UUID | None
    created_at: datetime

    @classmethod
    def of(cls, entry: LedgerEntry) -> Self:
        return cls(
            id=entry.id,
            kind=entry.kind,
            amount=entry.delta,
            balance_after=entry.balance_after.amount,
            order_id=entry.order_id,
            top_up_id=entry.top_up_id,
            created_at=entry.created_at,
        )


@dataclass(frozen=True, slots=True)
class IssuedToken:
    """A signed access token and how many seconds it lives."""

    access_token: str
    expires_in: int


@dataclass(frozen=True, slots=True)
class LoginView:
    token: IssuedToken
    customer: CustomerView


@dataclass(frozen=True, slots=True)
class TopUpView:
    """A top-up as its owner sees it: the shop's status only (D-0010), nothing of the operator's payment."""

    id: uuid.UUID
    amount: Decimal
    status: TopUpStatus
    credited_via: CreditedVia | None
    credited_at: datetime | None
    created_at: datetime
    currency: str = CURRENCY

    @classmethod
    def of(cls, top_up: TopUp) -> Self:
        return cls(
            id=top_up.id,
            amount=top_up.amount.amount,
            status=top_up.status,
            credited_via=top_up.credited_via,
            credited_at=top_up.credited_at,
            created_at=top_up.created_at,
        )


@dataclass(frozen=True, slots=True)
class TopUpCreatedView:
    """The answer to creating a top-up: the payment to confirm in the browser and whether this was a repeat.

    ``payment_id`` is the operator's payment the top-up holds, empty when the operator refused to make one.
    ``client_secret`` is empty as well once the top-up has ended: nothing is left to confirm. The secret is the
    operator's, asked again on a repeat, never stored (D-0031).
    """

    top_up: TopUpView
    payment_id: uuid.UUID | None
    client_secret: str | None
    replayed: bool


class WebhookOutcome(StrEnum):
    """What one request of the operator's webhook came to; every outcome but a bad signature answers 200."""

    APPLIED = "applied"
    DUPLICATE = "duplicate"
    LATE = "late"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class WebhookAckView:
    """What the receiver answers the operator: the outcome, never details of the shop."""

    outcome: WebhookOutcome


@dataclass(frozen=True, slots=True, kw_only=True)
class ReconciliationRunView:
    """A run of the reconciliation as the shop's panel sees it."""

    id: uuid.UUID
    trigger: ReconciliationTrigger
    status: ReconciliationStatus
    failure: ReconciliationFailure | None
    cursor_from: int
    cursor_to: int | None
    fetched: int
    recovered: int
    started_at: datetime
    finished_at: datetime | None

    @classmethod
    def of(cls, run: ReconciliationRun) -> Self:
        return cls(
            id=run.id,
            trigger=run.trigger,
            status=run.status,
            failure=run.failure,
            cursor_from=run.cursor_from,
            cursor_to=run.cursor_to,
            fetched=run.fetched,
            recovered=run.recovered,
            started_at=run.started_at,
            finished_at=run.finished_at,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ReconciliationItemView:
    """What a run did with one event of the operator's feed; ``top_up_id`` is empty for an unknown payment."""

    id: uuid.UUID
    run_id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    operator_payment_id: uuid.UUID
    top_up_id: uuid.UUID | None
    amount: Decimal
    action: ReconciliationAction
    created_at: datetime
