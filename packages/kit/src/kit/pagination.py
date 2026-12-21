"""Offset pagination primitives for query ports (D-0018, rule ``.claude/rules/pagination.md``).

A list is a window of ``limit`` rows after skipping ``offset`` in a stable order — the sort key, the id breaking ties;
a window without an order is never taken. The total is a separate ``count`` of the query port with the same
conditions and no ``ORDER BY``, ``LIMIT`` or ``OFFSET``. The page echoes ``limit`` and ``offset`` of the request.

A feed that a consumer reads under concurrent writes and must not lose a row of uses the same page only when its rows
are only appended and its order is the order of commits; the consumer keeps its offset (D-0017).
"""

from dataclasses import dataclass
from typing import Final

from kit.errors import ValidationFailedError

DEFAULT_PAGE_SIZE: Final = 20
MAX_PAGE_SIZE: Final = 100
# The bound of ``offset``: the driver binds it as a parameter, and a value past the store's integer fails the statement
# (500) instead of the request (422). Below int4 with room — no list comes near it.
MAX_OFFSET: Final = 2**31 - 1


@dataclass(frozen=True, slots=True)
class OffsetPageRequest:
    """A window of a list in a stable order: ``limit`` rows after skipping ``offset``."""

    limit: int = DEFAULT_PAGE_SIZE
    offset: int = 0

    def __post_init__(self) -> None:
        if not 1 <= self.limit <= MAX_PAGE_SIZE:
            raise ValidationFailedError(extra={"limit": f"от 1 до {MAX_PAGE_SIZE}"})
        if not 0 <= self.offset <= MAX_OFFSET:
            raise ValidationFailedError(extra={"offset": f"от 0 до {MAX_OFFSET}"})


@dataclass(frozen=True, slots=True)
class OffsetPage[T]:
    """The window and the size of the whole list; ``limit`` and ``offset`` echo the request."""

    items: list[T]
    total: int
    limit: int
    offset: int


def offset_page[T](items: list[T], total: int, request: OffsetPageRequest) -> OffsetPage[T]:
    """The page of a window a query read for ``request`` and the total its ``count`` gave."""
    return OffsetPage(items=items, total=total, limit=request.limit, offset=request.offset)
