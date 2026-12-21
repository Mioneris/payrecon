"""Request and response bodies.

Money leaves as a decimal string with two places (``"80.00"``): a JSON number is a double. No body carries money in:
the server takes an order's amount from the catalog, so ``extra="forbid"`` refuses a client's ``amount`` or ``price``.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict

from kit.pagination import OffsetPage
from shop.application.views import AccountView, CustomerView, LedgerEntryView, LoginView, OrderView, ProductView
from shop.domain.ledger import LedgerEntryKind
from shop.domain.order import OrderStatus


class DemoLoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID


class CustomerOut(BaseModel):
    id: uuid.UUID
    name: str

    @classmethod
    def of(cls, view: CustomerView) -> Self:
        return cls(id=view.id, name=view.name)


class CustomerPageOut(BaseModel):
    items: list[CustomerOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[CustomerView]) -> Self:
        return cls(
            items=[CustomerOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class AccessTokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - the OAuth token type, not a secret
    expires_in: int
    customer: CustomerOut

    @classmethod
    def of(cls, view: LoginView) -> Self:
        return cls(
            access_token=view.token.access_token,
            expires_in=view.token.expires_in,
            customer=CustomerOut.of(view.customer),
        )


class ProductOut(BaseModel):
    id: uuid.UUID
    sku: str
    title: str
    price: Decimal

    @classmethod
    def of(cls, view: ProductView) -> Self:
        return cls(id=view.id, sku=view.sku, title=view.title, price=view.price)


class ProductPageOut(BaseModel):
    items: list[ProductOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[ProductView]) -> Self:
        return cls(
            items=[ProductOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class PlaceOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID


class OrderOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    amount: Decimal
    status: OrderStatus
    created_at: datetime
    paid_at: datetime | None

    @classmethod
    def of(cls, view: OrderView) -> Self:
        return cls(
            id=view.id,
            product_id=view.product_id,
            amount=view.amount,
            status=view.status,
            created_at=view.created_at,
            paid_at=view.paid_at,
        )


class OrderPageOut(BaseModel):
    items: list[OrderOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[OrderView]) -> Self:
        return cls(
            items=[OrderOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class AccountOut(BaseModel):
    currency: str
    balance: Decimal

    @classmethod
    def of(cls, view: AccountView) -> Self:
        return cls(currency=view.currency, balance=view.balance)


class LedgerEntryOut(BaseModel):
    """``amount`` is signed: a debit is ``"-80.00"``, a credit ``"100.00"``; exactly one reference, by ``kind``."""

    id: uuid.UUID
    kind: LedgerEntryKind
    amount: Decimal
    balance_after: Decimal
    order_id: uuid.UUID | None
    top_up_id: uuid.UUID | None
    created_at: datetime

    @classmethod
    def of(cls, view: LedgerEntryView) -> Self:
        return cls(
            id=view.id,
            kind=view.kind,
            amount=view.amount,
            balance_after=view.balance_after,
            order_id=view.order_id,
            top_up_id=view.top_up_id,
            created_at=view.created_at,
        )


class LedgerEntryPageOut(BaseModel):
    items: list[LedgerEntryOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[LedgerEntryView]) -> Self:
        return cls(
            items=[LedgerEntryOut.of(view) for view in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )
