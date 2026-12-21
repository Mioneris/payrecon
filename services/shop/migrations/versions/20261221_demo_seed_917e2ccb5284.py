"""Demo seed: customers with an empty account each, and the product catalog.

Data only — the structure is the previous revision. Ids are fixed (UUID v7 form), so a client, the test stand and the
fuzz account (customer ``Fuzz``) know them in advance. Downgrade removes exactly these rows.

Revision ID: 917e2ccb5284
Revises: 71deeab265b0
Create Date: 2026-12-21 15:00:01.000000
"""

import uuid
from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "917e2ccb5284"
down_revision: str | Sequence[str] | None = "71deeab265b0"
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
PRODUCTS = sa.table(
    "products",
    sa.column("id", sa.Uuid()),
    sa.column("sku", sa.String()),
    sa.column("title", sa.String()),
    sa.column("price", sa.Numeric(18, 2)),
    schema=SCHEMA,
)


def _id(suffix: str) -> uuid.UUID:
    return uuid.UUID(f"0193f000-0000-7000-8000-{suffix:0>12}")


SEED_CUSTOMERS = [
    {"id": _id("1"), "name": "Анна"},
    {"id": _id("2"), "name": "Борис"},
    # The fuzz account (TOKEN_CMD of the qa stand): Schemathesis places its orders, tests never log in as it.
    {"id": _id("3"), "name": "Fuzz"},
]
SEED_ACCOUNTS = [
    {"id": _id(f"1{n:02}"), "customer_id": _id(str(n)), "currency": "USD", "balance": Decimal("0.00")}
    for n in (1, 2, 3)
]
SEED_PRODUCTS = [
    {"id": _id("201"), "sku": "HEADPHONES-80", "title": "Наушники", "price": Decimal("80.00")},
    {"id": _id("202"), "sku": "MUG-15", "title": "Кружка", "price": Decimal("15.00")},
    {"id": _id("203"), "sku": "BACKPACK-120", "title": "Рюкзак", "price": Decimal("120.50")},
]


def upgrade() -> None:
    op.bulk_insert(CUSTOMERS, SEED_CUSTOMERS)
    op.bulk_insert(ACCOUNTS, SEED_ACCOUNTS)
    op.bulk_insert(PRODUCTS, SEED_PRODUCTS)


def downgrade() -> None:
    # Orders placed on the seed would hold these rows by their RESTRICT keys: downgrade stops on them, as it should.
    op.execute(PRODUCTS.delete().where(PRODUCTS.c.id.in_([row["id"] for row in SEED_PRODUCTS])))
    op.execute(ACCOUNTS.delete().where(ACCOUNTS.c.id.in_([row["id"] for row in SEED_ACCOUNTS])))
    op.execute(CUSTOMERS.delete().where(CUSTOMERS.c.id.in_([row["id"] for row in SEED_CUSTOMERS])))
