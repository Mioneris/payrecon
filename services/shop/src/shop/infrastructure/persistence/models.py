"""ORM models of the ``shop`` schema.

Every model of the service lives in or is imported into this module, so ``METADATA`` carries every table.
Models never leave infrastructure: repositories and queries map them to the domain and to views.

No table takes ``SoftDeleteMixin``: customers, their accounts and products are a seed nothing deletes, and an order
is never deleted — paying it moves its status.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from kit.db.base import VersionMixin
from kit.db.enums import enum_column
from shop.domain.money import CURRENCY
from shop.domain.order import OrderStatus
from shop.infrastructure.persistence.base import Base

# numeric(18, 2): the bound ``Money`` checks in the domain (``MAX_AMOUNT``).
MONEY = Numeric(18, 2)


class CustomerModel(Base):
    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class AccountModel(Base):
    """The customer's balance: one account per customer, in the shop's one currency, never below zero."""

    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(f"currency = '{CURRENCY}'", name="currency_usd"),
        CheckConstraint("balance >= 0", name="balance_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="RESTRICT"), unique=True)
    currency: Mapped[str] = mapped_column(String(3))
    balance: Mapped[Decimal] = mapped_column(MONEY)


class ProductModel(Base):
    __tablename__ = "products"
    __table_args__ = (CheckConstraint("price > 0", name="price_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(32), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    price: Mapped[Decimal] = mapped_column(MONEY)


class OrderModel(VersionMixin, Base):
    """``created_at`` is the domain's moment of placing (the ``Clock`` port), not a server default."""

    __tablename__ = "orders"
    __table_args__ = (
        # The owner's list: WHERE customer_id = ? ORDER BY id DESC, keyset by id.
        Index("ix_orders_customer_id_id", "customer_id", "id"),
        # The foreign key's own index: a product's check of RESTRICT reads orders by it. Named here, because the
        # naming convention would put the schema into the name (``column_0_label``).
        Index("ix_orders_product_id", "product_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(f"(status = '{OrderStatus.PAID}') = (paid_at IS NOT NULL)", name="paid_at_matches_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="RESTRICT"))
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[OrderStatus] = mapped_column(enum_column(OrderStatus, name="order_status", length=16))
    created_at: Mapped[datetime]
    paid_at: Mapped[datetime | None]


# The service schema with every table registered: what migrations and drift checks compare against.
METADATA = Base.metadata
