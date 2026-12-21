"""Demo seed of 4.1: four more customers with an empty account each, for the hand demo of top-ups.

Data only — the structure is the previous revision. Ids are fixed (UUID v7 form), next to the first seed's
(``917e2ccb5284``). Downgrade removes exactly these rows.

Revision ID: c27e5f0a9b13
Revises: 4b1c7e9a2d50
Create Date: 2026-12-21 21:00:01.000000
"""

import uuid
from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "c27e5f0a9b13"
down_revision: str | Sequence[str] | None = "4b1c7e9a2d50"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "shop"

# Frozen copies of the tables as this revision knows them: the data is written with the shape it had then.
CUSTOMERS = sa.table("customers", sa.column("id", sa.Uuid()), sa.column("name", sa.String()), schema=SCHEMA)
ACCOUNTS = sa.table(
    "accounts",
    sa.column("id", sa.Uuid()),
    sa.column("customer_id", sa.Uuid()),
    sa.column("currency", sa.String()),
    sa.column("balance", sa.Numeric(18, 2)),
    schema=SCHEMA,
)


def _id(suffix: str) -> uuid.UUID:
    return uuid.UUID(f"0193f000-0000-7000-8000-{suffix:0>12}")


SEED_CUSTOMERS = [
    {"id": _id("4"), "name": "Вера"},
    {"id": _id("5"), "name": "Глеб"},
    {"id": _id("6"), "name": "Дина"},
    {"id": _id("7"), "name": "Егор"},
]
SEED_ACCOUNTS = [
    {"id": _id(f"1{n:02}"), "customer_id": _id(str(n)), "currency": "USD", "balance": Decimal("0.00")}
    for n in (4, 5, 6, 7)
]


def upgrade() -> None:
    op.bulk_insert(CUSTOMERS, SEED_CUSTOMERS)
    op.bulk_insert(ACCOUNTS, SEED_ACCOUNTS)


def downgrade() -> None:
    # Top-ups, orders and entries made by these customers hold the rows by their RESTRICT keys: downgrade stops on
    # them, as it should.
    op.execute(ACCOUNTS.delete().where(ACCOUNTS.c.id.in_([row["id"] for row in SEED_ACCOUNTS])))
    op.execute(CUSTOMERS.delete().where(CUSTOMERS.c.id.in_([row["id"] for row in SEED_CUSTOMERS])))
