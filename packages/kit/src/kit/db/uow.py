"""SQLAlchemy implementation of the ``UnitOfWork`` port."""

import logging
from types import TracebackType
from typing import Final, Self

from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from kit.db.integrity import (
    DEADLOCK_DETECTED,
    LOCK_NOT_AVAILABLE,
    QUERY_CANCELED,
    ConstraintErrors,
    sqlstate_of,
    translate,
)
from kit.errors import BusyError

logger = logging.getLogger(__name__)

_BUSY_SQLSTATES: Final = frozenset({LOCK_NOT_AVAILABLE, DEADLOCK_DETECTED, QUERY_CANCELED})


class SqlUnitOfWork:
    """Opens the transaction explicitly on enter; commits on clean exit, rolls back on exception.

    ``begin()`` fails if the session already autobegan a transaction: reads that must be consistent with the
    write belong inside the block. A known constraint violation (at flush or at commit) becomes the domain
    error from ``constraint_errors``; unknown ones propagate unchanged and end up as 500. A statement that waited
    for another transaction's rows past ``lock_timeout``, ran past ``statement_timeout`` (several such waits in a row),
    or was aborted by PostgreSQL to break a deadlock, becomes ``BusyError``: nothing was saved, the same request may
    succeed later.
    """

    def __init__(self, session: AsyncSession, constraint_errors: ConstraintErrors) -> None:
        self._session = session
        self._constraint_errors = constraint_errors

    async def __aenter__(self) -> Self:
        await self._session.begin()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if exc is not None:
            await self._session.rollback()
            if isinstance(exc, DBAPIError):
                self._raise_translated(exc)
            return
        try:
            await self._session.commit()
        except DBAPIError as commit_exc:
            await self._session.rollback()
            self._raise_translated(commit_exc)
            raise

    def _raise_translated(self, exc: DBAPIError) -> None:
        sqlstate = sqlstate_of(exc)
        if sqlstate in _BUSY_SQLSTATES:
            # The SQLSTATE tells a long wait, a deadlock and a statement timeout apart in the logs; the client gets the
            # same "repeat".
            logger.info("rows held by another transaction", extra={"error_code": BusyError.code, "sqlstate": sqlstate})
            raise BusyError from exc
        if not isinstance(exc, IntegrityError):
            return
        error = translate(exc, self._constraint_errors)
        if error is not None:
            logger.info("constraint violation translated", extra={"error_code": error.code, **error.extra})
            raise error from exc
