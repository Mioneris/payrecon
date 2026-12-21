"""ORM models of the ``paymock`` schema.

Every model of the service lives in or is imported into this module, so ``METADATA`` carries every table.
Models never leave infrastructure: repositories and queries map them to the domain and to views.

Only a fault rule takes ``SoftDeleteMixin``: a payment is never deleted — it settles or expires — an event is only
ever inserted (the feed is append-only, D-0018), and a delivery ends in a status.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CHAR, BigInteger, CheckConstraint, ForeignKey, Index, Numeric, Sequence, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from kit.db.base import SoftDeleteMixin, VersionMixin
from kit.db.enums import enum_column
from paymock.domain.card import FailureCode
from paymock.domain.deliveries import DeliveryFailure, DeliveryStatus, DeliveryTrigger
from paymock.domain.events import EventType
from paymock.domain.faults import MAX_DELAY_S, MAX_REMAINING, FaultMode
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


# The expiry reconciliation: WHERE status = 'requires_payment' AND expires_at <= ? ORDER BY expires_at — only unpaid
# payments are in it, so the index stays as small as the payments in flight.
Index(
    "ix_payments_expires_at_requires_payment",
    PaymentModel.expires_at,
    postgresql_where=PaymentModel.status == PaymentStatus.REQUIRES_PAYMENT,
)


class FaultRuleModel(VersionMixin, SoftDeleteMixin, Base):
    """A rule of the panel; ``created_at`` and ``updated_at`` are the domain's moments (the ``Clock`` port)."""

    __tablename__ = "fault_rules"
    __table_args__ = (
        CheckConstraint(f"(mode = '{FaultMode.DELAY}') = (delay_s IS NOT NULL)", name="delay_matches_mode"),
        CheckConstraint(f"delay_s BETWEEN 1 AND {MAX_DELAY_S}", name="delay_s_range"),
        # 0 is a spent rule: it stays in history.
        CheckConstraint(f"remaining BETWEEN 0 AND {MAX_REMAINING}", name="remaining_range"),
        Index("ix_fault_rules_payment_id", "payment_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    mode: Mapped[FaultMode] = mapped_column(enum_column(FaultMode, name="fault_mode", length=16))
    delay_s: Mapped[int | None]
    remaining: Mapped[int | None]
    event_type: Mapped[EventType | None] = mapped_column(enum_column(EventType, name="event_type", length=32))
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


# The panel's list: live rules, newest first (ORDER BY created_at DESC, id DESC OFFSET ? LIMIT ?).
Index(
    "ix_fault_rules_created_at_id_live",
    FaultRuleModel.created_at.desc(),
    FaultRuleModel.id.desc(),
    postgresql_where=FaultRuleModel.is_deleted.is_(False),
)


class WebhookDeliveryModel(VersionMixin, Base):
    """One delivery of one event. ``next_attempt_at`` is the dispatcher's queue: set exactly while ``scheduled``."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        CheckConstraint("attempt >= 0", name="attempt_not_negative"),
        CheckConstraint("response_code BETWEEN 100 AND 599", name="response_code_range"),
        CheckConstraint(
            f"(status = '{DeliveryStatus.SCHEDULED}') = (next_attempt_at IS NOT NULL)",
            name="next_attempt_matches_status",
        ),
        CheckConstraint(
            f"(status = '{DeliveryStatus.DELIVERED}') = (delivered_at IS NOT NULL)", name="delivered_matches_status"
        ),
        CheckConstraint(f"status <> '{DeliveryStatus.DROPPED}' OR attempt = 0", name="dropped_never_attempted"),
        Index("ix_webhook_deliveries_event_id", "event_id"),
        Index("ix_webhook_deliveries_fault_rule_id", "fault_rule_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="RESTRICT"))
    trigger: Mapped[DeliveryTrigger] = mapped_column(enum_column(DeliveryTrigger, name="delivery_trigger", length=16))
    fault: Mapped[FaultMode | None] = mapped_column(enum_column(FaultMode, name="fault_mode", length=16))
    fault_rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fault_rules.id", ondelete="RESTRICT"))
    status: Mapped[DeliveryStatus] = mapped_column(enum_column(DeliveryStatus, name="delivery_status", length=16))
    attempt: Mapped[int] = mapped_column(server_default="0")
    response_code: Mapped[int | None]
    last_failure: Mapped[DeliveryFailure | None] = mapped_column(
        enum_column(DeliveryFailure, name="delivery_failure", length=32)
    )
    next_attempt_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


# The dispatcher: WHERE status = 'scheduled' AND next_attempt_at <= ? ORDER BY next_attempt_at — only pending rows.
Index(
    "ix_webhook_deliveries_due",
    WebhookDeliveryModel.next_attempt_at,
    postgresql_where=WebhookDeliveryModel.status == DeliveryStatus.SCHEDULED,
)
# The panel's journal: ORDER BY created_at DESC, id DESC OFFSET ? LIMIT ?.
Index("ix_webhook_deliveries_created_at_id", WebhookDeliveryModel.created_at.desc(), WebhookDeliveryModel.id.desc())


# The service schema with every table registered: what migrations and drift checks compare against.
METADATA = Base.metadata
