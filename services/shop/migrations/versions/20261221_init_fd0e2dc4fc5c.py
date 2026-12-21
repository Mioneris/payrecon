"""Init: the first, empty revision of the shop schema.

The schema and its ``alembic_version`` table are created by the migration environment (``kit.db.migrations``)
before any revision runs, so there is nothing to create here yet.

Revision ID: fd0e2dc4fc5c
Revises:
Create Date: 2026-12-21 13:09:31.485546
"""

from collections.abc import Sequence

revision: str = "fd0e2dc4fc5c"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Nothing to create: the schema comes from the migration environment."""


def downgrade() -> None:
    """Nothing to drop: the schema outlives its revisions."""
