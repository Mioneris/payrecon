"""``CurrentPrincipal`` over HTTP: the bearer token of the current request, checked once and cached."""

from fastapi import Request

from kit.auth.authenticator import Authenticator
from kit.auth.errors import TokenExpiredError, TokenInvalidError, TokenMissingError, UserRevokedError
from kit.authz import Principal
from kit.errors import AppError, ForbiddenError
from kit.redis import RedisUnavailableError

# What every authenticated entry may answer, for ``error_responses``: no, bad, expired token; revoked user; the
# revocation list out of reach (the token is then refused with 503, not accepted unchecked).
AUTH_ERRORS: tuple[type[AppError], ...] = (
    TokenMissingError,
    TokenInvalidError,
    TokenExpiredError,
    UserRevokedError,
    RedisUnavailableError,
)
# An entry open to one staff role only adds the refusal of everyone else.
ROLE_ZONE_ERRORS: tuple[type[AppError], ...] = (*AUTH_ERRORS, ForbiddenError)

_SCHEME = "bearer"


class BearerPrincipal:
    def __init__(self, request: Request, authenticator: Authenticator) -> None:
        self._request = request
        self._authenticator = authenticator
        self._principal: Principal | None = None

    async def get(self) -> Principal:
        if self._principal is None:
            self._principal = await self._authenticator.authenticate(self._token())
        return self._principal

    def _token(self) -> str | None:
        header = self._request.headers.get("authorization")
        if header is None:
            return None
        scheme, _, token = header.partition(" ")
        if scheme.lower() != _SCHEME or not token:
            raise TokenInvalidError
        return token.strip()
