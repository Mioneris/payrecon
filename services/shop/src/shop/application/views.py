"""What clients read: plain data, built from the domain or straight from the read side."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Self

from shop.domain.ledger import LedgerEntry, LedgerEntryKind
from shop.domain.money import CURRENCY
from shop.domain.order import Order, OrderStatus
from shop.domain.product import Product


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
