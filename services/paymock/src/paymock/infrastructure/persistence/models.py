"""ORM models of the ``paymock`` schema.

Every model of the service lives in or is imported into this module, so ``METADATA`` carries every table.
Models never leave infrastructure: repositories and queries map them to the domain and to views.

No table takes ``SoftDeleteMixin``: a payment is never deleted — it settles or expires — and an event is only ever
inserted (the feed is append-only, D-0018).
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CHAR, BigInteger, CheckConstraint, ForeignKey, Index, Numeric, Sequence, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from kit.db.base import VersionMixin
from kit.db.enums import enum_column
from paymock.domain.card import FailureCode
from paymock.domain.events import EventType
from paymock.domain.money import CURRENCY
from paymock.domain.payment import PaymentStatus
from paymock.infrastructure.persistence.base import SCHEMA, Base

# numeric(18, 2): the bound ``Money`` checks in the domain (``MAX_AMOUNT``).
MONEY = Numeric(18, 2)

# The position of an event in the feed. Taken under the feed lock, so seq order is commit order (D-0017).
EVENTS_SEQ = Sequence("events_seq", metadata=Base.metadata, schema=SCHEMA)

_SETTLED_CARD = (
    f"(status = '{PaymentStatus.SUCCEEDED}' AND card_last4 IS NOT NULL AND failure_code IS NULL)"
    f" OR (status = '{PaymentStatus.FAILED}' AND card_last4 IS NOT NULL AND failure_code IS NOT NULL)"
    f" OR (status IN ('{PaymentStatus.REQUIRES_PAYMENT}', '{PaymentStatus.EXPIRED}')"
    " AND card_last4 IS NULL AND failure_code IS NULL)"
)


class PaymentModel(VersionMixin, Base):
    """``created_at``, ``updated_at`` and ``expires_at`` are the domain's moments (the ``Clock`` port).

    ``merchant_id`` has no foreign key: the one merchant is configuration, not a row (B14).
    """

    __tablename__ = "payments"
    __table_args__ = (
        # A key creates one payment per merchant: a repeat finds it here (ON CONFLICT), a race too.
        UniqueConstraint("merchant_id", "idempotency_key", name="uq_payments_merchant_id_idempotency_key"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(f"currency = '{CURRENCY}'", name="currency_usd"),
        CheckConstraint(_SETTLED_CARD, name="card_matches_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    merchant_id: Mapped[uuid.UUID]
    merchant_reference: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(255))
    client_secret: Mapped[str] = mapped_column(String(64))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[PaymentStatus] = mapped_column(enum_column(PaymentStatus, name="payment_status", length=32))
    card_last4: Mapped[str | None] = mapped_column(CHAR(4))
    failure_code: Mapped[FailureCode | None] = mapped_column(enum_column(FailureCode, name="failure_code", length=32))
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class EventModel(Base):
    """One fact of one payment; rows are only inserted, never changed or removed (D-0018).

    ``id`` is the domain event's ``event_id``; ``created_at`` its ``occurred_at``.
    """

    __tablename__ = "events"
    __table_args__ = (
        # The foreign key's own index: a payment's check of RESTRICT reads events by it. Named here, because the
        # naming convention would put the schema into the name (``column_0_label``).
        Index("ix_events_payment_id", "payment_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="RESTRICT"))
    type: Mapped[EventType] = mapped_column(enum_column(EventType, name="event_type", length=32))
    # The feed's order and its index: ORDER BY seq OFFSET ? LIMIT ?.
    seq: Mapped[int] = mapped_column(BigInteger, unique=True)
    created_at: Mapped[datetime]


# The service schema with every table registered: what migrations and drift checks compare against.
METADATA = Base.metadata
