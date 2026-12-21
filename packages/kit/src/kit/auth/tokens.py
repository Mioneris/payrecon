"""Issue and verify access tokens.

Contract with identity, which issues the tokens: EdDSA signature, ``kid`` header for key rotation, required
``exp``/``iss``/``aud``/``sub``, ``sub`` is the user UUID. A staff member's token also carries ``access`` — a section to
``view`` | ``full`` map, a missing section meaning no access. The super-admin's token carries ``sa: true``: the subject
lives outside the platform's users; no other value is written or accepted. Any other claim is ignored. The verifier pins
the algorithm list: the token header never chooses how it is checked.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key, load_pem_public_key

from kit.auth.errors import TokenExpiredError, TokenInvalidError
from kit.authz import AccessLevel, Principal

ALGORITHM = "EdDSA"
_REQUIRED_CLAIMS = ["exp", "iat", "iss", "aud", "sub"]


def load_public_key(pem: str) -> Ed25519PublicKey:
    key = load_pem_public_key(pem.encode())
    if not isinstance(key, Ed25519PublicKey):
        msg = "access token public key must be Ed25519"
        raise TypeError(msg)
    return key


def load_private_key(pem: str) -> Ed25519PrivateKey:
    key = load_pem_private_key(pem.encode(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        msg = "access token signing key must be Ed25519"
        raise TypeError(msg)
    return key


@dataclass(frozen=True, slots=True)
class VerifiedToken:
    """A genuine token: who it names and when it was issued (Unix seconds) — the moment revocation is compared to."""

    principal: Principal
    issued_at: int


class TokenVerifier:
    def __init__(
        self,
        public_keys: Mapping[str, Ed25519PublicKey],
        *,
        issuer: str,
        audience: str,
        leeway: timedelta = timedelta(seconds=10),
    ) -> None:
        self._keys = public_keys
        self._issuer = issuer
        self._audience = audience
        self._leeway = leeway

    def verify(self, token: str) -> VerifiedToken:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
            key = self._keys.get(kid) if isinstance(kid, str) else None
            if key is None:
                raise TokenInvalidError
            claims = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                issuer=self._issuer,
                audience=self._audience,
                leeway=self._leeway,
                options={"require": _REQUIRED_CLAIMS},
            )
            principal = Principal(
                user_id=uuid.UUID(claims["sub"]),
                access=_access(claims.get("access")),
                super_admin=_super_admin(claims.get("sa")),
            )
            return VerifiedToken(principal=principal, issued_at=int(claims["iat"]))
        except jwt.ExpiredSignatureError as exc:
            raise TokenExpiredError from exc
        except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
            raise TokenInvalidError from exc


def _super_admin(raw: object) -> bool:
    # ``True == 1``: only the identity check tells the JSON ``true`` from a number.
    if raw is None:
        return False
    if raw is not True:
        raise TokenInvalidError
    return True


def _access(raw: object) -> dict[str, AccessLevel]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise TokenInvalidError
    access: dict[str, AccessLevel] = {}
    for section, level in cast("dict[object, object]", raw).items():
        if not isinstance(section, str) or not isinstance(level, str) or level not in AccessLevel:
            raise TokenInvalidError
        access[section] = AccessLevel(level)
    return access


class TokenIssuer:
    """Signs access tokens. Used by identity in production and by the test stand to mint tokens."""

    def __init__(self, private_key: Ed25519PrivateKey, *, kid: str, issuer: str, audience: str) -> None:
        self._key = private_key
        self._kid = kid
        self._issuer = issuer
        self._audience = audience

    def issue(self, principal: Principal, *, now: datetime, ttl: timedelta) -> str:
        claims: dict[str, object] = {
            "sub": str(principal.user_id),
            "iss": self._issuer,
            "aud": self._audience,
            "iat": now,
            "exp": now + ttl,
        }
        if principal.access:
            claims["access"] = {section: principal.access[section].value for section in sorted(principal.access)}
        if principal.super_admin:
            claims["sa"] = True
        return jwt.encode(claims, self._key, algorithm=ALGORITHM, headers={"kid": self._kid})
