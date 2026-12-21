"""Fault rules, webhook deliveries and the expiry index of payments.

A delivery row is written in the transaction of its event, with the fault rule that applies; the dispatcher takes due
``scheduled`` rows by ``ix_webhook_deliveries_due`` (D-0024). A rule is only soft-deleted, a delivery ends in a
status. The expiry reconciliation reads unpaid payments by ``ix_payments_expires_at_requires_payment``. New tables
and an index, no data.

Revision ID: 12d3def76534
Revises: 3a1f0c9d7b52
Create Date: 2026-12-21 22:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "12d3def76534"
down_revision: str | Sequence[str] | None = "3a1f0c9d7b52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "paymock"
# Frozen copies: a migration describes the schema as it was then, not as the code is today.
FAULT_MODES = ("deliver", "drop", "delay")
EVENT_TYPES = ("payment.succeeded", "payment.failed", "payment.expired")
DELIVERY_TRIGGERS = ("auto", "manual")
DELIVERY_STATUSES = ("scheduled", "delivered", "failed", "dropped")
DELIVERY_FAILURES = ("timeout", "connection_error", "http_status")
MAX_DELAY_S = 3600
MAX_REMAINING = 1000


def _enum(values: tuple[str, ...], name: str, length: int) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=length)


def upgrade() -> None:
    op.create_index(
        "ix_payments_expires_at_requires_payment",
        "payments",
        ["expires_at"],
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'requires_payment'"),
    )
    op.create_table(
        "fault_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("mode", _enum(FAULT_MODES, "fault_mode", 16), nullable=False),
        sa.Column("delay_s", sa.Integer(), nullable=True),
        sa.Column("remaining", sa.Integer(), nullable=True),
        sa.Column("event_type", _enum(EVENT_TYPES, "event_type", 32), nullable=True),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(mode = 'delay') = (delay_s IS NOT NULL)", name=op.f("ck_fault_rules_delay_matches_mode")),
        sa.CheckConstraint(f"delay_s BETWEEN 1 AND {MAX_DELAY_S}", name=op.f("ck_fault_rules_delay_s_range")),
        sa.CheckConstraint(f"remaining BETWEEN 0 AND {MAX_REMAINING}", name=op.f("ck_fault_rules_remaining_range")),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            [f"{SCHEMA}.payments.id"],
            name=op.f("fk_fault_rules_payment_id_payments"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fault_rules")),
        schema=SCHEMA,
    )
    op.create_index("ix_fault_rules_payment_id", "fault_rules", ["payment_id"], schema=SCHEMA)
    op.create_index(
        "ix_fault_rules_created_at_id_live",
        "fault_rules",
        [sa.text("created_at DESC"), sa.text("id DESC")],
        schema=SCHEMA,
        postgresql_where=sa.text("is_deleted IS false"),
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("trigger", _enum(DELIVERY_TRIGGERS, "delivery_trigger", 16), nullable=False),
        sa.Column("fault", _enum(FAULT_MODES, "fault_mode", 16), nullable=True),
        sa.Column("fault_rule_id", sa.Uuid(), nullable=True),
        sa.Column("status", _enum(DELIVERY_STATUSES, "delivery_status", 16), nullable=False),
        sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
        sa.Column("response_code", sa.Integer(), nullable=True),
        sa.Column("last_failure", _enum(DELIVERY_FAILURES, "delivery_failure", 32), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint("attempt >= 0", name=op.f("ck_webhook_deliveries_attempt_not_negative")),
        sa.CheckConstraint("response_code BETWEEN 100 AND 599", name=op.f("ck_webhook_deliveries_response_code_range")),
        sa.CheckConstraint(
            "(status = 'scheduled') = (next_attempt_at IS NOT NULL)",
            name=op.f("ck_webhook_deliveries_next_attempt_matches_status"),
        ),
        sa.CheckConstraint(
            "(status = 'delivered') = (delivered_at IS NOT NULL)",
            name=op.f("ck_webhook_deliveries_delivered_matches_status"),
        ),
        sa.CheckConstraint(
            "status <> 'dropped' OR attempt = 0", name=op.f("ck_webhook_deliveries_dropped_never_attempted")
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            [f"{SCHEMA}.events.id"],
            name=op.f("fk_webhook_deliveries_event_id_events"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["fault_rule_id"],
            [f"{SCHEMA}.fault_rules.id"],
            name=op.f("fk_webhook_deliveries_fault_rule_id_fault_rules"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_deliveries")),
        schema=SCHEMA,
    )
    op.create_index("ix_webhook_deliveries_event_id", "webhook_deliveries", ["event_id"], schema=SCHEMA)
    op.create_index("ix_webhook_deliveries_fault_rule_id", "webhook_deliveries", ["fault_rule_id"], schema=SCHEMA)
    op.create_index(
        "ix_webhook_deliveries_due",
        "webhook_deliveries",
        ["next_attempt_at"],
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'scheduled'"),
    )
    op.create_index(
        "ix_webhook_deliveries_created_at_id",
        "webhook_deliveries",
        [sa.text("created_at DESC"), sa.text("id DESC")],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_index("ix_webhook_deliveries_created_at_id", table_name="webhook_deliveries", schema=SCHEMA)
    op.drop_index("ix_webhook_deliveries_due", table_name="webhook_deliveries", schema=SCHEMA)
    op.drop_index("ix_webhook_deliveries_fault_rule_id", table_name="webhook_deliveries", schema=SCHEMA)
    op.drop_index("ix_webhook_deliveries_event_id", table_name="webhook_deliveries", schema=SCHEMA)
    op.drop_table("webhook_deliveries", schema=SCHEMA)
    op.drop_index("ix_fault_rules_created_at_id_live", table_name="fault_rules", schema=SCHEMA)
    op.drop_index("ix_fault_rules_payment_id", table_name="fault_rules", schema=SCHEMA)
    op.drop_table("fault_rules", schema=SCHEMA)
    op.drop_index("ix_payments_expires_at_requires_payment", table_name="payments", schema=SCHEMA)
