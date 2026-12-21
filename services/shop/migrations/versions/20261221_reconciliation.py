"""Reconciliation with the operator's feed: its runs, what each run did with an event, the cursor in the feed; a top-up
names the run that recovered it.

At most one run is ``running`` (a partial unique index) — the store's guard behind the lock of the cursor row. The
cursor's one row is not inserted here: the repository makes it on first use (``INSERT … ON CONFLICT DO NOTHING``), so
the revision changes no data. Every existing top-up is credited by the webhook or not at all, so the CHECK of
``recovered_by_run_id`` holds for them as they are; runs are never deleted, so its foreign key needs no index.

Revision ID: 5e2a9c71d3f8
Revises: c27e5f0a9b13
Create Date: 2026-12-21 23:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5e2a9c71d3f8"
down_revision: str | Sequence[str] | None = "c27e5f0a9b13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "shop"
# Frozen copies: a migration describes the schema as it was then, not as the code is today.
TRIGGERS = ("schedule", "manual")
STATUSES = ("running", "succeeded", "failed", "abandoned")
FAILURES = ("operator_unavailable", "operator_rejected", "feed_behind_cursor", "event_failed")
ACTIONS = ("recovered", "marked_failed", "marked_expired", "already_applied", "unknown_payment")


def _enum(values: tuple[str, ...], name: str, length: int) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=length)


def upgrade() -> None:
    op.create_table(
        "reconciliation_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("trigger", _enum(TRIGGERS, "reconciliation_trigger", 16), nullable=False),
        sa.Column("status", _enum(STATUSES, "reconciliation_status", 16), nullable=False),
        sa.Column("cursor_from", sa.BigInteger(), nullable=False),
        sa.Column("cursor_to", sa.BigInteger(), nullable=True),
        sa.Column("fetched", sa.Integer(), nullable=False),
        sa.Column("recovered", sa.Integer(), nullable=False),
        sa.Column("failure", _enum(FAILURES, "reconciliation_failure", 32), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("cursor_from >= 0", name=op.f("ck_reconciliation_runs_cursor_from_not_negative")),
        sa.CheckConstraint(
            "fetched >= 0 AND recovered >= 0 AND recovered <= fetched",
            name=op.f("ck_reconciliation_runs_counts_consistent"),
        ),
        sa.CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)",
            name=op.f("ck_reconciliation_runs_finished_at_matches_status"),
        ),
        sa.CheckConstraint(
            "(status = 'succeeded') = (cursor_to IS NOT NULL)",
            name=op.f("ck_reconciliation_runs_cursor_to_matches_status"),
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (failure IS NOT NULL)",
            name=op.f("ck_reconciliation_runs_failure_matches_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reconciliation_runs")),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_reconciliation_runs_running",
        "reconciliation_runs",
        ["status"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_index("ix_reconciliation_runs_started_at_id", "reconciliation_runs", ["started_at", "id"], schema=SCHEMA)

    op.create_table(
        "reconciliation_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("operator_payment_id", sa.Uuid(), nullable=False),
        sa.Column("top_up_id", sa.Uuid(), nullable=True),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("action", _enum(ACTIONS, "reconciliation_action", 16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(action = 'unknown_payment') = (top_up_id IS NULL)",
            name=op.f("ck_reconciliation_items_top_up_unless_unknown"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            [f"{SCHEMA}.reconciliation_runs.id"],
            name=op.f("fk_reconciliation_items_run_id_reconciliation_runs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["top_up_id"],
            [f"{SCHEMA}.top_ups.id"],
            name=op.f("fk_reconciliation_items_top_up_id_top_ups"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reconciliation_items")),
        sa.UniqueConstraint("run_id", "event_id", name="uq_reconciliation_items_run_id_event_id"),
        schema=SCHEMA,
    )
    op.create_index("ix_reconciliation_items_run_id_id", "reconciliation_items", ["run_id", "id"], schema=SCHEMA)
    op.create_index("ix_reconciliation_items_top_up_id", "reconciliation_items", ["top_up_id"], schema=SCHEMA)

    op.create_table(
        "reconciliation_cursor",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("position", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_reconciliation_cursor_single_row")),
        sa.CheckConstraint("position >= 0", name=op.f("ck_reconciliation_cursor_position_not_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reconciliation_cursor")),
        schema=SCHEMA,
    )

    op.add_column("top_ups", sa.Column("recovered_by_run_id", sa.Uuid(), nullable=True), schema=SCHEMA)
    op.create_foreign_key(
        op.f("fk_top_ups_recovered_by_run_id_reconciliation_runs"),
        "top_ups",
        "reconciliation_runs",
        ["recovered_by_run_id"],
        ["id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_top_ups_recovered_matches_credit"),
        "top_ups",
        "(credited_via IS NOT DISTINCT FROM 'reconciliation') = (recovered_by_run_id IS NOT NULL)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    # Indexes and constraints go with their tables and the column.
    op.drop_constraint(op.f("ck_top_ups_recovered_matches_credit"), "top_ups", schema=SCHEMA, type_="check")
    op.drop_constraint(
        op.f("fk_top_ups_recovered_by_run_id_reconciliation_runs"), "top_ups", schema=SCHEMA, type_="foreignkey"
    )
    op.drop_column("top_ups", "recovered_by_run_id", schema=SCHEMA)
    op.drop_table("reconciliation_cursor", schema=SCHEMA)
    op.drop_table("reconciliation_items", schema=SCHEMA)
    op.drop_table("reconciliation_runs", schema=SCHEMA)
