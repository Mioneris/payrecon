"""``PanelAccess`` over HTTP: the shop's panel key as a bearer token (D-0033), as paymock takes its merchant's key.

The key is compared by its SHA-256 digest with ``compare_digest``: equal lengths, constant time — the comparison does
not tell how much of a guess was right. A customer's token is just another wrong key here. Both refusals answer
``WWW-Authenticate: Bearer`` (the kit's 401 mapping).
"""

import hashlib
import hmac
from dataclasses import dataclass
from typing import Final, Self

from fastapi import Request

from kit.errors import AppError
from shop.domain.errors import PanelKeyInvalidError, PanelKeyMissingError

# What every entry of the panel may answer, for ``error_responses``.
PANEL_ERRORS: tuple[type[AppError], ...] = (PanelKeyMissingError, PanelKeyInvalidError)

_SCHEME: Final = "bearer"


def _digest(key: str) -> bytes:
    return hashlib.sha256(key.encode()).digest()


@dataclass(frozen=True, slots=True)
class PanelCredentials:
    """The digest of the configured panel key; the key itself is not kept."""

    key_sha256: bytes

    @classmethod
    def of(cls, key: str) -> Self:
        return cls(key_sha256=_digest(key))


class BearerPanelKey:
    def __init__(self, request: Request, credentials: PanelCredentials) -> None:
        self._request = request
        self._credentials = credentials

    async def check(self) -> None:
        header = self._request.headers.get("authorization")
        if header is None:
            raise PanelKeyMissingError
        scheme, _, key = header.partition(" ")
        key = key.strip()
        if scheme.lower() != _SCHEME or not key or not hmac.compare_digest(_digest(key), self._credentials.key_sha256):
            raise PanelKeyInvalidError
