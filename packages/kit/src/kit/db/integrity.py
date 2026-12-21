"""Translate constraint violations into domain errors by constraint name.

With SQLAlchemy 2.0 + asyncpg the driver exception sits at ``exc.orig.__cause__`` (``exc.orig`` is the DBAPI
adapter wrapper, not an asyncpg error). Names are deterministic thanks to ``NAMING_CONVENTION``.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from sqlalchemy.exc import DBAPIError, IntegrityError

from kit.errors import AppError


@dataclass(frozen=True, slots=True)
class ConstraintViolation:
    constraint: str | None
    sqlstate: str | None


def violation_of(exc: IntegrityError) -> ConstraintViolation:
    # asyncpg ships no type stubs, so its error attributes are read defensively instead of via isinstance.
    cause = exc.orig.__cause__ if exc.orig is not None else None
    constraint: object = getattr(cause, "constraint_name", None)
    return ConstraintViolation(
        constraint=constraint if isinstance(constraint, str) else None, sqlstate=sqlstate_of(exc)
    )


type ConstraintErrors = Mapping[str, type[AppError]]
"""Constraint name -> error raised instead of the IntegrityError. Declared by each service in its DI setup."""


# The statement waited for a lock longer than ``lock_timeout``.
LOCK_NOT_AVAILABLE: Final = "55P03"
# PostgreSQL broke a cycle of transactions waiting for each other's rows by aborting this one.
DEADLOCK_DETECTED: Final = "40P01"
# The statement ran past ``statement_timeout``. On a hot row that is a lock wait too: one statement may wait for the
# row several times in a row, ``lock_timeout`` limits each wait and never their sum. A merely slow statement, or one
# cancelled by an administrator, has the same code; it was rolled back as well, so "repeat" is still a true answer.
QUERY_CANCELED: Final = "57014"


def sqlstate_of(exc: DBAPIError) -> str | None:
    cause = exc.orig.__cause__ if exc.orig is not None else None
    sqlstate: object = getattr(cause, "sqlstate", None) or getattr(exc.orig, "sqlstate", None)
    return sqlstate if isinstance(sqlstate, str) else None


def translate(exc: IntegrityError, errors: ConstraintErrors) -> AppError | None:
    violation = violation_of(exc)
    error_type = errors.get(violation.constraint) if violation.constraint else None
    return error_type(extra={"constraint": violation.constraint}) if error_type else None
