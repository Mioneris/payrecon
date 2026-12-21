"""Webhook signature: one implementation for the sender (paymock) and the receiver (shop).

Header form (after ``Stripe-Signature``, not verified against the original — an assumption of 3.2):
``<name>: t=<unix seconds>,v1=<hex HMAC-SHA256(secret, f"{t}." + raw body)>``. The timestamp is part of what is
signed, so a captured request cannot be replayed outside the tolerance window. The sender stamps every attempt anew.
Several ``v1`` entries are allowed (secret rotation): one match is enough.
"""

import hashlib
import hmac
from enum import StrEnum
from typing import Final

DEFAULT_TOLERANCE_S: Final = 300
_SIGNED_SCHEME: Final = "v1"
_TIMESTAMP_KEY: Final = "t"
_HEX_DIGITS: Final = frozenset("0123456789abcdef")


class SignatureFailure(StrEnum):
    MALFORMED = "malformed"
    EXPIRED = "expired"
    MISMATCH = "mismatch"


class WebhookSignatureError(Exception):
    """The signature header does not prove the body came from the holder of the secret.

    Not an ``AppError``: the receiver decides what a refusal looks like on its own edge.
    """

    def __init__(self, reason: SignatureFailure) -> None:
        self.reason = reason
        super().__init__(f"webhook signature {reason}")


def _digest(secret: str, body: bytes, timestamp: int) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def signature_header(secret: str, body: bytes, timestamp: int) -> str:
    """Value of the signature header for ``body`` sent at ``timestamp`` (unix seconds)."""
    return f"{_TIMESTAMP_KEY}={timestamp},{_SIGNED_SCHEME}={_digest(secret, body, timestamp)}"


def _parse(header: str) -> tuple[int, list[str]]:
    timestamp: int | None = None
    signatures: list[str] = []
    for part in header.split(","):
        key, sep, value = part.strip().partition("=")
        if not sep:
            raise WebhookSignatureError(SignatureFailure.MALFORMED)
        if key == _TIMESTAMP_KEY:
            if not value.isascii() or not value.isdigit():
                raise WebhookSignatureError(SignatureFailure.MALFORMED)
            timestamp = int(value)
        elif key == _SIGNED_SCHEME:
            if not value or not set(value) <= _HEX_DIGITS:
                raise WebhookSignatureError(SignatureFailure.MALFORMED)
            signatures.append(value)
    if timestamp is None or not signatures:
        raise WebhookSignatureError(SignatureFailure.MALFORMED)
    return timestamp, signatures


def verify(secret: str, body: bytes, header: str, *, now: int, tolerance_s: int = DEFAULT_TOLERANCE_S) -> None:
    """Accept the request or raise ``WebhookSignatureError`` with the reason.

    ``|now - t| == tolerance_s`` still passes. Digests are compared in constant time.
    """
    timestamp, signatures = _parse(header)
    if abs(now - timestamp) > tolerance_s:
        raise WebhookSignatureError(SignatureFailure.EXPIRED)
    expected = _digest(secret, body, timestamp)
    if not any(hmac.compare_digest(expected, candidate) for candidate in signatures):
        raise WebhookSignatureError(SignatureFailure.MISMATCH)
