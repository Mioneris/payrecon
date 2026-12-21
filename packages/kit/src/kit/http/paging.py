"""Query parameters of a cursor page — the same ``limit`` and ``cursor`` on every list of every service.

``cursor`` declares no pattern and no length: the schema would answer ``validation_failed``, while every unusable
cursor is ``invalid_cursor``, refused by the decoder (``kit.pagination``). An empty ``cursor`` is no cursor: the
first page (D-0014) — a client passing the first page's ``next_cursor`` on as an empty value starts the list.
"""

from typing import Annotated

from fastapi import Query

from kit.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, KeyPageRequest, PageRequest, decode_cursor


def page_request(
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query()] = None,
) -> PageRequest:
    """FastAPI dependency of a list ordered by id: ``page: Annotated[PageRequest, Depends(page_request)]``."""
    return PageRequest(limit=limit, after=decode_cursor(cursor) if cursor else None)


def key_page_request(
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query()] = None,
) -> KeyPageRequest:
    """FastAPI dependency of a list with its own order; the query of the list decodes the cursor by its key."""
    return KeyPageRequest(limit=limit, cursor=cursor or None)
