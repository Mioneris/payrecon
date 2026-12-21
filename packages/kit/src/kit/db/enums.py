"""Enum columns stored as VARCHAR + named CHECK, and a drift check against the live database.

Values (not member names) are stored and exposed in the API. Changing the value set always needs a hand-written
migration that swaps the CHECK; ``find_enum_drift`` catches a value added in code without that migration.
"""

import re
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import Enum, MetaData, text
from sqlalchemy.ext.asyncio import AsyncConnection


def _values(enum: type[StrEnum]) -> list[str]:
    return [member.value for member in enum]


def enum_column[E: StrEnum](enum: type[E], *, name: str, length: int) -> Enum:
    """Column type for a closed set. ``name`` becomes the CHECK name via the naming convention.

    ``length`` is explicit and has headroom: it is part of the schema, not derived from today's longest value.
    """
    longest = max(len(member.value) for member in enum)
    if length < longest:
        msg = f"length {length} is shorter than value of {longest} chars in {enum.__name__}"
        raise ValueError(msg)
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        values_callable=_values,
        length=length,
        validate_strings=True,
    )


@dataclass(frozen=True, slots=True)
class EnumDrift:
    table: str
    column: str
    in_code_only: frozenset[str]
    in_database_only: frozenset[str]


_QUOTED = re.compile(r"'((?:[^']|'')*)'")

_CHECK_SQL = text(
    """
    SELECT pg_get_constraintdef(c.oid) AS definition
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE c.contype = 'c' AND n.nspname = :schema AND t.relname = :table AND c.conname = :name
    """,
)


async def find_enum_drift(connection: AsyncConnection, metadata: MetaData) -> list[EnumDrift]:
    """Compare every enum column of ``metadata`` with the value list in its CHECK constraint in the database."""
    drifts: list[EnumDrift] = []
    for table in metadata.sorted_tables:
        for column in table.columns:
            if not isinstance(column.type, Enum) or column.type.native_enum:
                continue
            expected = frozenset(column.type.enums)
            constraint_name = f"ck_{table.name}_{column.type.name}"
            definition = (
                await connection.execute(
                    _CHECK_SQL,
                    {"schema": table.schema, "table": table.name, "name": constraint_name},
                )
            ).scalar_one_or_none()
            actual = frozenset(v.replace("''", "'") for v in _QUOTED.findall(definition or ""))
            if expected != actual:
                drifts.append(EnumDrift(table.name, column.name, expected - actual, actual - expected))
    return drifts
