"""Payments and the event feed.

A payment is created by the merchant's key and settled once by a test card or by its deadline. Every settlement writes
one event; ``seq`` from ``events_seq`` is the event's position in the feed the merchant reconciles by (D-0017,
D-0018). Events are only inserted. New tables, no data.

Revision ID: 3a1f0c9d7b52
Revises: f4ca9c3d96c1
Create Date: 2026-12-21 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3a1f0c9d7b52"
down_revision: str | Sequence[str] | None = "f4ca9c3d96c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "paymock"
# Frozen copies: a migration describes the schema as it was then, not as the code is today.
PAYMENT_STATUSES = ("requires_payment", "succeeded", "failed", "expired")
FAILURE_CODES = ("card_declined", "insufficient_funds")
EVENT_TYPES = ("payment.succeeded", "payment.failed", "payment.expired")


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("merchant_id", sa.Uuid(), nullable=False),
        sa.Column("merchant_reference", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("client_secret", sa.String(length=64), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "status",
            sa.Enum(*PAYMENT_STATUSES, name="payment_status", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("card_last4", sa.CHAR(length=4), nullable=True),
        sa.Column(
            "failure_code",
            sa.Enum(*FAILURE_CODES, name="failure_code", native_enum=False, create_constraint=True, length=32),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payments_amount_positive")),
        sa.CheckConstraint("currency = 'USD'", name=op.f("ck_payments_currency_usd")),
        sa.CheckConstraint(
            "(status = 'succeeded' AND card_last4 IS NOT NULL AND failure_code IS NULL)"
            " OR (status = 'failed' AND card_last4 IS NOT NULL AND failure_code IS NOT NULL)"
            " OR (status IN ('requires_payment', 'expired') AND card_last4 IS NULL AND failure_code IS NULL)",
            name=op.f("ck_payments_card_matches_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
        sa.UniqueConstraint("merchant_id", "idempotency_key", name="uq_payments_merchant_id_idempotency_key"),
        schema=SCHEMA,
    )
    op.execute(sa.schema.CreateSequence(sa.Sequence("events_seq", schema=SCHEMA)))
    op.create_table(
        "events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column(
            "type",
            sa.Enum(*EVENT_TYPES, name="event_type", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            [f"{SCHEMA}.payments.id"],
            name=op.f("fk_events_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
        sa.UniqueConstraint("seq", name=op.f("uq_events_seq")),
        schema=SCHEMA,
    )
    op.create_index("ix_events_payment_id", "events", ["payment_id"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_events_payment_id", table_name="events", schema=SCHEMA)
    op.drop_table("events", schema=SCHEMA)
    op.execute(sa.schema.DropSequence(sa.Sequence("events_seq", schema=SCHEMA)))
    op.drop_table("payments", schema=SCHEMA)
