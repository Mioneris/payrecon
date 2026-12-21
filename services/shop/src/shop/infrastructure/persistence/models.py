"""ORM models of the ``shop`` schema.

Every model of the service lives in or is imported into this module, so ``METADATA`` carries every table.
Models never leave infrastructure: repositories and queries map them to the domain and to views.

No table takes ``SoftDeleteMixin``: customers, their accounts and products are a seed nothing deletes, an order is
never deleted — paying it moves its status — and a ledger entry is only ever inserted.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from kit.db.base import VersionMixin
from kit.db.enums import enum_column
from shop.domain.ledger import LedgerEntryKind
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
    """The customer's balance: one account per customer, in the shop's one currency, never below zero.

    The balance is the sum of the account's ledger entries (I1); every payment updates this one row under its lock, so
    the table stands at ``fillfactor = 70`` (set in the revision of ``ledger_entries``): the new row version fits the
    same page and the update stays HOT.
    """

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


class LedgerEntryModel(Base):
    """One change of one balance; rows are only inserted.

    ``amount`` is signed — a debit is negative (D-0015) — so the balance is ``SUM(amount)`` with no ``CASE``.
    ``top_up_id`` has no foreign key until the top-ups table exists.
    """

    __tablename__ = "ledger_entries"
    __table_args__ = (
        # The owner's feed: WHERE account_id = ? ORDER BY id DESC, keyset by id; also the account key's own index.
        Index("ix_ledger_entries_account_id_id", "account_id", "id"),
        CheckConstraint("(order_id IS NULL) <> (top_up_id IS NULL)", name="one_reference"),
        CheckConstraint(
            f"(kind = '{LedgerEntryKind.ORDER_DEBIT}') = (order_id IS NOT NULL)", name="reference_matches_kind"
        ),
        CheckConstraint(
            f"(kind = '{LedgerEntryKind.ORDER_DEBIT}' AND amount < 0) "
            f"OR (kind = '{LedgerEntryKind.TOPUP_CREDIT}' AND amount > 0)",
            name="amount_sign",
        ),
        CheckConstraint("balance_after >= 0", name="balance_after_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    kind: Mapped[LedgerEntryKind] = mapped_column(enum_column(LedgerEntryKind, name="ledger_entry_kind", length=16))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    balance_after: Mapped[Decimal] = mapped_column(MONEY)
    # Unique: an order is paid once and a top-up credited once (I3) — the store's own guard behind the account lock.
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), unique=True)
    top_up_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)
    created_at: Mapped[datetime]


# The service schema with every table registered: what migrations and drift checks compare against.
METADATA = Base.metadata
