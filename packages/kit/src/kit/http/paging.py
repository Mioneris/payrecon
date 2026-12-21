"""Query parameters of a list page — the same ``limit`` and ``offset`` on every list of every service (D-0018).

Both bounds live in the schema, so a value out of range or not an integer is ``validation_failed`` before anything
runs, and clients (and the fuzzer) see a bounded integer.
"""

from typing import Annotated

from fastapi import Query

from kit.pagination import DEFAULT_PAGE_SIZE, MAX_OFFSET, MAX_PAGE_SIZE, OffsetPageRequest


def offset_page_request(
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> OffsetPageRequest:
    """FastAPI dependency of a list page: ``page: Annotated[OffsetPageRequest, Depends(offset_page_request)]``."""
    return OffsetPageRequest(limit=limit, offset=offset)
