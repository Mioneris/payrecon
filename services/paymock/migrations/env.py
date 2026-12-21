"""Alembic environment of the paymock service: everything is in ``kit.db.migrations``."""

from kit.db.engine import database_url
from kit.db.migrations import run_migrations
from kit.settings import PostgresSettings, from_env
from paymock.infrastructure.persistence.base import SCHEMA
from paymock.infrastructure.persistence.models import METADATA

run_migrations(METADATA, schema=SCHEMA, url=database_url(from_env(PostgresSettings)))
