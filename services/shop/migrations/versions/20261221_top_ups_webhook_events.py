"""Top-ups, the journal of the operator's webhook and the inbox; the ledger's top-up becomes a foreign key.

``webhook_events.event_id`` is indexed, not unique: a duplicate of an event is a row of its own, the inbox makes the
event apply once (D-0030). The ledger's ``top_up_id`` gets its foreign key now that the table exists; no credit is
stored before this revision, so every existing row satisfies it (``qa/stand/migrate_verify.sql``).

Revision ID: 4b1c7e9a2d50
Revises: 61ddd1055652
Create Date: 2026-12-21 21:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4b1c7e9a2d50"
down_revision: str | Sequence[str] | None = "61ddd1055652"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "shop"
# Frozen copies: a migration describes the schema as it was then, not as the code is today.
TOP_UP_STATUSES = ("created", "pending", "succeeded", "failed", "expired")
CREDITED_VIA = ("webhook", "reconciliation")
WEBHOOK_OUTCOMES = ("applied", "duplicate", "late", "rejected")


def upgrade() -> None:
    op.create_table(
        "top_ups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column(
            "status",
            sa.Enum(*TOP_UP_STATUSES, name="top_up_status", native_enum=False, create_constraint=True, length=16),
            nullable=False,
        ),
        sa.Column("operator_payment_id", sa.Uuid(), nullable=True),
        sa.Column(
            "credited_via",
            sa.Enum(*CREDITED_VIA, name="credited_via", native_enum=False, create_constraint=True, length=16),
            nullable=True,
        ),
        sa.Column("credited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount > 0", name=op.f("ck_top_ups_amount_positive")),
        sa.CheckConstraint(
            "(status = 'succeeded') = (credited_via IS NOT NULL AND credited_at IS NOT NULL)",
            name=op.f("ck_top_ups_credit_matches_status"),
        ),
        sa.CheckConstraint(
            "status <> 'pending' OR operator_payment_id IS NOT NULL", name=op.f("ck_top_ups_pending_has_payment")
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            [f"{SCHEMA}.customers.id"],
            name=op.f("fk_top_ups_customer_id_customers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_top_ups")),
        sa.UniqueConstraint("customer_id", "idempotency_key", name="uq_top_ups_customer_id_idempotency_key"),
        sa.UniqueConstraint("operator_payment_id", name=op.f("uq_top_ups_operator_payment_id")),
        schema=SCHEMA,
    )
    op.create_index("ix_top_ups_customer_id_id", "top_ups", ["customer_id", "id"], schema=SCHEMA)

    op.create_table(
        "webhook_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=True),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("type", sa.String(length=64), nullable=True),
        sa.Column("signature_ok", sa.Boolean(), nullable=False),
        sa.Column(
            "outcome",
            sa.Enum(*WEBHOOK_OUTCOMES, name="webhook_outcome", native_enum=False, create_constraint=True, length=16),
            nullable=False,
        ),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("signature_ok OR outcome = 'rejected'", name=op.f("ck_webhook_events_unsigned_rejected")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_events")),
        schema=SCHEMA,
    )
    op.create_index("ix_webhook_events_event_id", "webhook_events", ["event_id"], schema=SCHEMA)

    op.create_table(
        "inbox",
        sa.Column("consumer", sa.String(length=128), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("consumer", "event_id", name=op.f("pk_inbox")),
        schema=SCHEMA,
    )
    op.create_index("ix_inbox_received_at", "inbox", ["received_at"], schema=SCHEMA)

    op.create_foreign_key(
        op.f("fk_ledger_entries_top_up_id_top_ups"),
        "ledger_entries",
        "top_ups",
        ["top_up_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    # Indexes and constraints go with their tables; the ledger keeps its credits, only their key loses the table.
    op.drop_constraint(op.f("fk_ledger_entries_top_up_id_top_ups"), "ledger_entries", schema=SCHEMA, type_="foreignkey")
    op.drop_table("inbox", schema=SCHEMA)
    op.drop_table("webhook_events", schema=SCHEMA)
    op.drop_table("top_ups", schema=SCHEMA)
