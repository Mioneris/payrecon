"""``CurrentMerchant`` over HTTP: the merchant's API key as a bearer token, the form of a Stripe secret key.

The key is compared by its SHA-256 digest with ``compare_digest``: equal lengths, constant time — the comparison does
not tell how much of a guess was right. Both refusals answer ``WWW-Authenticate: Bearer`` (the kit's 401 mapping).
"""

import hashlib
import hmac
import uuid
from dataclasses import dataclass
from typing import Final, Self

from fastapi import Request

from kit.errors import AppError
from paymock.application.views import Merchant
from paymock.domain.errors import ApiKeyInvalidError, ApiKeyMissingError

# What every entry of the merchant may answer, for ``error_responses``.
MERCHANT_ERRORS: tuple[type[AppError], ...] = (ApiKeyMissingError, ApiKeyInvalidError)

_SCHEME: Final = "bearer"


def _digest(key: str) -> bytes:
    return hashlib.sha256(key.encode()).digest()


@dataclass(frozen=True, slots=True)
class MerchantCredentials:
    """The configured merchant and the digest of its key; the key itself is not kept."""

    merchant_id: uuid.UUID
    api_key_sha256: bytes

    @classmethod
    def of(cls, merchant_id: uuid.UUID, api_key: str) -> Self:
        return cls(merchant_id=merchant_id, api_key_sha256=_digest(api_key))


class BearerMerchant:
    def __init__(self, request: Request, credentials: MerchantCredentials) -> None:
        self._request = request
        self._credentials = credentials

    async def get(self) -> Merchant:
        header = self._request.headers.get("authorization")
        if header is None:
            raise ApiKeyMissingError
        scheme, _, key = header.partition(" ")
        key = key.strip()
        if (
            scheme.lower() != _SCHEME
            or not key
            or not hmac.compare_digest(_digest(key), self._credentials.api_key_sha256)
        ):
            raise ApiKeyInvalidError
        return Merchant(id=self._credentials.merchant_id)
