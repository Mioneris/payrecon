"""Alembic ``env.py`` body shared by services.

A service's ``env.py`` is imports and one call::

    from kit.db.migrations import run_migrations
    run_migrations(models.METADATA, schema=SCHEMA, url=database_url(from_env(PostgresSettings)))

``models.METADATA``, not ``Base.metadata``: the latter stays empty until the models module is imported.

What it guarantees:
- the schema is created if missing and ``alembic_version`` lives inside it;
- autogenerate sees only this service's schema: read-only models of foreign schemas are ignored;
- concurrent runs (two pods, a job and a developer) serialize on an advisory lock instead of racing.
"""

import asyncio
from collections.abc import Callable, Collection
from typing import Any

from alembic import context
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.runtime.environment import IncludeNameFn, NameFilterParentNames
from sqlalchemy import URL, Column, Connection, Dialect, MetaData, Table, inspect, text
from sqlalchemy.engine.interfaces import ReflectedColumn
from sqlalchemy.engine.reflection import Inspector
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from sqlalchemy.schema import CreateSchema, SchemaItem

type _IncludeObject = Callable[[SchemaItem, str | None, str, bool, SchemaItem | None], bool]


def _reflect_only(schema: str) -> IncludeNameFn:
    """Reflect nothing outside the service schema.

    In the shared database every other service's schema is visible. Reflecting them costs time and races with
    their own migrations (a table dropped mid-reflection raises ``NoSuchTableError``), so they are skipped by name
    before reflection, not filtered after it.
    """

    def include_name(name: str | None, type_: str, parent_names: NameFilterParentNames) -> bool:
        del parent_names
        return name == schema if type_ == "schema" else True

    return include_name


def _only_schema(schema: str) -> _IncludeObject:
    def include_object(
        obj: SchemaItem,
        name: str | None,
        type_: str,
        reflected: bool,  # noqa: FBT001 - positional by alembic contract
        compare_to: SchemaItem | None,
    ) -> bool:
        del name, reflected, compare_to
        if type_ == "table":
            return getattr(obj, "schema", None) == schema
        return True

    return include_object


def _run(connection: Connection, metadata: MetaData, schema: str) -> None:
    context.configure(
        connection=connection,
        target_metadata=metadata,
        version_table_schema=schema,
        include_schemas=True,
        include_name=_reflect_only(schema),
        include_object=_only_schema(schema),
        compare_type=True,
    )
    with context.begin_transaction():
        # Transaction-scoped lock: released by commit or by the connection dying with a crashed pod.
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"alembic:{schema}"})
        connection.execute(CreateSchema(schema, if_not_exists=True))
        context.run_migrations()


async def _run_online(metadata: MetaData, schema: str, url: URL) -> None:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run, metadata, schema)
    finally:
        await engine.dispose()


def run_migrations(metadata: MetaData, *, schema: str, url: URL) -> None:
    if context.is_offline_mode():
        msg = "offline SQL generation is not supported: migrations always run against a database"
        raise RuntimeError(msg)
    asyncio.run(_run_online(metadata, schema, url))


def _diff(connection: Connection, metadata: MetaData, schema: str) -> list[object]:
    # Same options as ``_run``: the comparison must see the database exactly as migrations do.
    migration_context = MigrationContext.configure(
        connection,
        opts={
            "version_table_schema": schema,
            "include_schemas": True,
            "include_name": _reflect_only(schema),
            "include_object": _only_schema(schema),
            "compare_type": True,
        },
    )
    return list(compare_metadata(migration_context, metadata))


async def find_schema_drift(connection: AsyncConnection, metadata: MetaData, *, schema: str) -> list[object]:
    """Differences between ORM models and the migrated database, as autogenerate would see them.

    Empty after ``upgrade head`` means migrations and models agree. Catches a model change without a migration,
    a hand-edited migration that diverged, and DDL silently skipped at migration time (for example a foreign key
    declared with ``use_alter=True``: ``CREATE TABLE`` omits it and ``op.create_table`` never adds it back).
    """
    return await connection.run_sync(_diff, metadata, schema)


async def find_foreign_drift(
    connection: AsyncConnection,
    metadata: MetaData,
    *,
    own_schema: str,
    schemas: Collection[str] | None = None,
) -> list[str]:
    """Read models of other services' tables (``persistence/foreign/<svc>.py``) against what the database holds.

    The owner of a table migrates it alone; a renamed, retyped or now nullable column the reader relies on otherwise
    surfaces only at run time. Reported per column: a missing table or column, another type, a column that may be NULL
    where the model expects a value. The service's own schema is ``find_schema_drift``'s. ``schemas`` narrows the
    check to those foreign schemas; ``None`` checks every one the metadata reads.
    """
    return await connection.run_sync(_foreign_drift, metadata, own_schema, schemas)


class ForeignSourceMissingError(RuntimeError):
    """A foreign schema switched on as a source is not there in the shape its read models expect."""


async def ensure_foreign_sources(
    engine: AsyncEngine, metadata: MetaData, *, own_schema: str, schemas: Collection[str]
) -> None:
    """Refuse to start while a switched-on source lacks the tables its read models expect.

    A source switched off is the documented "no source yet" behaviour and is not looked at; one switched on without
    its tables would fail on the first request that reads it, so the process does not start instead.
    """
    if not schemas:
        return
    async with engine.connect() as connection:
        problems = await find_foreign_drift(connection, metadata, own_schema=own_schema, schemas=schemas)
    if problems:
        raise ForeignSourceMissingError("foreign sources are not ready: " + "; ".join(sorted(problems)))


def _foreign_drift(
    connection: Connection, metadata: MetaData, own_schema: str, schemas: Collection[str] | None
) -> list[str]:
    inspector = inspect(connection)
    foreign = [
        table
        for table in metadata.tables.values()
        if table.schema not in {None, own_schema} and (schemas is None or table.schema in schemas)
    ]
    return [problem for table in foreign for problem in _table_drift(inspector, table, connection.dialect)]


def _table_drift(inspector: Inspector, table: Table, dialect: Dialect) -> list[str]:
    if not inspector.has_table(table.name, schema=table.schema):
        return [f"{table.fullname}: no such table"]
    actual = {column["name"]: column for column in inspector.get_columns(table.name, schema=table.schema)}
    return [
        problem
        for column in table.columns
        if (problem := _column_drift(table, column, actual.get(column.name), dialect)) is not None
    ]


def _column_drift(table: Table, expected: Column[Any], actual: ReflectedColumn | None, dialect: Dialect) -> str | None:
    where = f"{table.fullname}.{expected.name}"
    if actual is None:
        return f"{where}: no such column"
    expected_type, actual_type = expected.type.compile(dialect=dialect), actual["type"].compile(dialect=dialect)
    if expected_type != actual_type:
        return f"{where}: {actual_type} in the database, {expected_type} expected"
    if not expected.nullable and actual["nullable"]:
        return f"{where}: may be NULL in the database, a value expected"
    return None
