"""Ledger entries: the append-only record of every change of an account's balance.

The amount is signed (D-0015): an order debit is negative, a top-up credit positive, so a balance is ``SUM(amount)``.
``accounts`` goes to ``fillfactor = 70``: every payment updates its account row under a lock, and the free room on the
page keeps that update HOT. No data changes: the seeded accounts are empty, so they have no entries to match.

Revision ID: 61ddd1055652
Revises: 917e2ccb5284
Create Date: 2026-12-21 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "61ddd1055652"
down_revision: str | Sequence[str] | None = "917e2ccb5284"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "shop"
# Frozen copies: a migration describes the schema as it was then, not as the code is today.
LEDGER_ENTRY_KINDS = ("order_debit", "topup_credit")
ACCOUNTS_FILLFACTOR = 70


def upgrade() -> None:
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                *LEDGER_ENTRY_KINDS, name="ledger_entry_kind", native_enum=False, create_constraint=True, length=16
            ),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("balance_after", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("top_up_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("(order_id IS NULL) <> (top_up_id IS NULL)", name=op.f("ck_ledger_entries_one_reference")),
        sa.CheckConstraint(
            "(kind = 'order_debit') = (order_id IS NOT NULL)", name=op.f("ck_ledger_entries_reference_matches_kind")
        ),
        sa.CheckConstraint(
            "(kind = 'order_debit' AND amount < 0) OR (kind = 'topup_credit' AND amount > 0)",
            name=op.f("ck_ledger_entries_amount_sign"),
        ),
        sa.CheckConstraint("balance_after >= 0", name=op.f("ck_ledger_entries_balance_after_not_negative")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            [f"{SCHEMA}.accounts.id"],
            name=op.f("fk_ledger_entries_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            [f"{SCHEMA}.orders.id"],
            name=op.f("fk_ledger_entries_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ledger_entries")),
        sa.UniqueConstraint("order_id", name=op.f("uq_ledger_entries_order_id")),
        sa.UniqueConstraint("top_up_id", name=op.f("uq_ledger_entries_top_up_id")),
        schema=SCHEMA,
    )
    op.create_index("ix_ledger_entries_account_id_id", "ledger_entries", ["account_id", "id"], schema=SCHEMA)
    # Storage only: no rewrite, the free room applies to pages written from now on.
    op.execute(sa.text(f"ALTER TABLE {SCHEMA}.accounts SET (fillfactor = {ACCOUNTS_FILLFACTOR})"))


def downgrade() -> None:
    op.execute(sa.text(f"ALTER TABLE {SCHEMA}.accounts RESET (fillfactor)"))
    op.drop_index("ix_ledger_entries_account_id_id", table_name="ledger_entries", schema=SCHEMA)
    op.drop_table("ledger_entries", schema=SCHEMA)
