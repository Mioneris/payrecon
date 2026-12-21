"""Declarative base pieces.

Each service builds its own ``Base`` bound to its schema::

    class Base(DeclarativeBase):
        metadata = service_metadata("ref_orders")
        type_annotation_map = TYPE_ANNOTATION_MAP

ORM models live in infrastructure and never leave it: repositories map them to domain entities.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, MetaData, func, text
from sqlalchemy.orm import Mapped, mapped_column

# Deterministic constraint names: errors are translated by constraint name, and migrations stay readable.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


# Every ``Mapped[datetime]`` is timestamptz: event time is always stored with its zone. A calendar day without time
# is ``Mapped[date]``. Without this map SQLAlchemy emits ``timestamp without time zone``.
TYPE_ANNOTATION_MAP: dict[Any, Any] = {datetime: DateTime(timezone=True)}


def service_metadata(schema: str) -> MetaData:
    return MetaData(schema=schema, naming_convention=NAMING_CONVENTION)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # ``onupdate`` (client side) puts now() into every ORM UPDATE; ``server_onupdate`` would need a trigger.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class VersionMixin:
    """The aggregate's version (``AggregateRoot.version``) on its root row: stored, so numbering of its events goes on.

    Every aggregate root table takes it, events or not yet: an event added later then numbers from the right value.
    """

    version: Mapped[int] = mapped_column(server_default=text("0"))


class SoftDeleteMixin:
    """Rows are never hard-deleted. Every read filters ``is_deleted`` explicitly in its repository or query.

    No standalone index on the flag: a boolean alone is not selective. Tables add partial indexes
    ``WHERE NOT is_deleted`` that match their real queries.
    """

    is_deleted: Mapped[bool] = mapped_column(server_default="false")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
