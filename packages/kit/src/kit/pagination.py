"""Cursor pagination primitives for query ports.

Two cursors, both opaque to the client:

- the id cursor: a list ordered by id alone. UUIDv7 ids are time-ordered, so ``ORDER BY id`` gives a stable,
  index-backed order without a separate ``(created_at, id)`` key; the cursor is the last item's id.
- the key cursor: a list ordered by other columns, the id breaking ties. The cursor carries the values of the order key
  of the last item and its id, so the next page starts from the position itself — a row taken away between the pages
  (a favorite removed, a banner deleted) does not cut the list off. Only the query knows its key, so the query encodes
  and decodes it; the use case passes the cursor on as it came.

Every list has a hard upper limit. A cursor a decoder cannot read — a wrong alphabet or length, a key of another
composition, a value the store does not hold — is refused with ``InvalidCursorError``, never by the schema of the query
parameter: a client has one code to act on. A cursor is not signed: one that reads as a position is taken as one, also
when it came from another list with the same key composition.
"""

import base64
import binascii
import json
import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Final, cast

from kit.errors import ValidationFailedError

DEFAULT_PAGE_SIZE: Final = 20
MAX_PAGE_SIZE: Final = 100
# What ``encode_cursor`` produces: 16 id bytes in URL-safe base64 without padding — always 22 characters.
# ``decode_cursor`` refuses anything else before decoding it.
CURSOR_PATTERN: Final = r"^[A-Za-z0-9_-]{22}$"
# The longest key a service keeps in a cursor is a name of 100 characters: JSON escapes a character into at most six
# bytes, so the whole cursor stays under ~900 characters of base64. A cursor the system made must always pass the
# pattern ``decode_key_cursor`` checks. The bound is also what keeps the JSON parser safe: a document nested some
# hundred thousand levels deep raises ``RecursionError``, not ``ValueError``.
KEY_CURSOR_MAX: Final = 1024
KEY_CURSOR_PATTERN: Final = rf"^[A-Za-z0-9_-]{{22,{KEY_CURSOR_MAX}}}$"

type KeyValue = int | str | Decimal | datetime | uuid.UUID

# What PostgreSQL holds, so what a key the system made can carry: a query binds the values of a cursor straight into
# its SQL, and a value out of the store's range fails the statement (500) instead of refusing the cursor. An integer
# key is an ``integer`` column (``literal(int)`` binds as one) — a wider key needs a wider bound here first; a number
# is a ``numeric`` (up to 131072 digits before the point, 16383 after); text is UTF-8 without NUL — a lone surrogate,
# which JSON can carry, has no UTF-8 form.
_INTEGER_MIN: Final = -(2**31)
_INTEGER_MAX: Final = 2**31 - 1
_NUMERIC_DIGITS_BEFORE: Final = 131_072
_NUMERIC_DIGITS_AFTER: Final = 16_383
_SURROGATE: Final = re.compile("[\ud800-\udfff]")


class InvalidCursorError(ValidationFailedError):
    code = "invalid_cursor"
    default_message = "Некорректный курсор страницы"


def _check_limit(limit: int) -> None:
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValidationFailedError(extra={"limit": f"от 1 до {MAX_PAGE_SIZE}"})


@dataclass(frozen=True, slots=True)
class PageRequest:
    limit: int = DEFAULT_PAGE_SIZE
    after: uuid.UUID | None = None

    def __post_init__(self) -> None:
        _check_limit(self.limit)


@dataclass(frozen=True, slots=True)
class KeyPageRequest:
    """A page of a list with its own order: ``cursor`` stays as the client sent it until the query decodes it."""

    limit: int = DEFAULT_PAGE_SIZE
    cursor: str | None = None

    def __post_init__(self) -> None:
        _check_limit(self.limit)


@dataclass(frozen=True, slots=True)
class CursorPage[T]:
    items: list[T]
    next_cursor: str | None


# The bound of ``offset``: the driver binds it as a parameter, and a value past the store's integer fails the statement
# (500) instead of the request (422). Below int4 with room — no list comes near it.
MAX_OFFSET: Final = 2**31 - 1


@dataclass(frozen=True, slots=True)
class OffsetPageRequest:
    """A window of a list in a stable order: ``limit`` rows after skipping ``offset`` (D-0018)."""

    limit: int = DEFAULT_PAGE_SIZE
    offset: int = 0

    def __post_init__(self) -> None:
        _check_limit(self.limit)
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


def _to_base64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _from_base64(cursor: str) -> bytes:
    return base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))


def _ensure_format(cursor: str, pattern: str) -> None:
    """Refuse a cursor of a wrong alphabet or length before anything decodes it."""
    if re.fullmatch(pattern, cursor) is None:
        raise InvalidCursorError


def encode_cursor(last_id: uuid.UUID) -> str:
    return _to_base64(last_id.bytes)


def decode_cursor(cursor: str) -> uuid.UUID:
    _ensure_format(cursor, CURSOR_PATTERN)
    try:
        return uuid.UUID(bytes=_from_base64(cursor))
    except (binascii.Error, ValueError) as exc:
        raise InvalidCursorError from exc


def page_from_rows[T](rows: list[T], request: PageRequest, id_of: Callable[[T], uuid.UUID]) -> CursorPage[T]:
    """Build a page from ``limit + 1`` fetched rows: the extra row only proves that a next page exists."""
    items = rows[: request.limit]
    has_more = len(rows) > request.limit
    return CursorPage(items=items, next_cursor=encode_cursor(id_of(items[-1])) if has_more else None)


def _held(value: KeyValue) -> bool:
    """Whether the store holds the value as it is: the bounds of ``integer`` and ``numeric``, UTF-8 text without NUL."""
    match value:
        case int():
            return _INTEGER_MIN <= value <= _INTEGER_MAX
        case str():
            return "\x00" not in value and _SURROGATE.search(value) is None
        case Decimal():
            if not value.is_finite():
                return False
            exponent = cast("int", value.as_tuple().exponent)
            return exponent >= -_NUMERIC_DIGITS_AFTER and value.adjusted() < _NUMERIC_DIGITS_BEFORE
        case _:
            return True


def _plain(value: KeyValue) -> int | str:
    """A key value as JSON keeps it: an integer as a number, everything else as text that gives the value back."""
    match value:
        case bool():
            msg = "a cursor key holds no booleans"
            raise TypeError(msg)
        case _ if not _held(value):
            msg = "a cursor key holds only values the store holds"
            raise TypeError(msg)
        case int() | str():
            return value
        case datetime() if value.tzinfo is None:
            msg = "a cursor key holds only zone-aware moments"
            raise TypeError(msg)
        case datetime():
            return value.isoformat()
        case Decimal() | uuid.UUID():
            return str(value)


def _moment(plain: str) -> datetime:
    moment = datetime.fromisoformat(plain)
    if moment.tzinfo is None:
        raise InvalidCursorError
    return moment


def _number(plain: str) -> Decimal:
    number = Decimal(plain)
    if not number.is_finite():
        raise InvalidCursorError
    return number


# How a value kept as text comes back; an integer is kept as a JSON number and read apart.
_FROM_TEXT: Final[Mapping[type[KeyValue], Callable[[str], KeyValue]]] = {
    str: str,
    datetime: _moment,
    Decimal: _number,
    uuid.UUID: uuid.UUID,
}


def _restored(plain: object, kind: type[KeyValue]) -> KeyValue:
    """The value of the given kind back from JSON; anything else is not a cursor the system made."""
    if kind is int:
        if isinstance(plain, int) and not isinstance(plain, bool) and _held(plain):
            return plain
        raise InvalidCursorError
    if not isinstance(plain, str):
        raise InvalidCursorError
    try:
        value = _FROM_TEXT[kind](plain)
    except (ValueError, InvalidOperation) as exc:
        raise InvalidCursorError from exc
    if not _held(value):
        raise InvalidCursorError
    return value


def _last_id(plain: object) -> uuid.UUID:
    if not isinstance(plain, str):
        raise InvalidCursorError
    try:
        return uuid.UUID(plain)
    except ValueError as exc:
        raise InvalidCursorError from exc


def encode_key_cursor(values: Sequence[KeyValue], last_id: uuid.UUID) -> str:
    """The position after a row: the values of the order key and the id, as compact JSON in URL-safe base64."""
    document = json.dumps([*map(_plain, values), str(last_id)], ensure_ascii=False, separators=(",", ":"))
    return _to_base64(document.encode())


def decode_key_cursor(cursor: str, kinds: Sequence[type[KeyValue]]) -> tuple[tuple[KeyValue, ...], uuid.UUID]:
    """The values of the order key, of the given kinds, and the id; what does not read as such a key is refused."""
    _ensure_format(cursor, KEY_CURSOR_PATTERN)
    try:
        document: object = json.loads(_from_base64(cursor).decode())
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidCursorError from exc
    if not isinstance(document, list):
        raise InvalidCursorError
    parts = cast("list[object]", document)
    if len(parts) != len(kinds) + 1:
        raise InvalidCursorError
    *plain, last = parts
    values = tuple(_restored(value, kind) for value, kind in zip(plain, kinds, strict=True))
    return values, _last_id(last)


def key_page_from_rows[T](
    rows: list[T], request: KeyPageRequest, key_of: Callable[[T], tuple[Sequence[KeyValue], uuid.UUID]]
) -> CursorPage[T]:
    """Build a page from ``limit + 1`` fetched rows; the cursor is the position after the last item shown."""
    items = rows[: request.limit]
    if len(rows) <= request.limit:
        return CursorPage(items=items, next_cursor=None)
    return CursorPage(items=items, next_cursor=encode_key_cursor(*key_of(items[-1])))
