"""Turn a bearer token into a ``Principal``: signature and claims first, revocation second."""

from kit.auth.errors import TokenMissingError, UserRevokedError
from kit.auth.revocation import RevocationList
from kit.auth.tokens import TokenVerifier
from kit.authz import Principal


class Authenticator:
    def __init__(self, verifier: TokenVerifier, revocations: RevocationList) -> None:
        self._verifier = verifier
        self._revocations = revocations

    async def authenticate(self, token: str | None) -> Principal:
        if not token:
            raise TokenMissingError
        # Order matters: an unsigned token must not cost a Redis round trip, nor reveal revocation state.
        verified = self._verifier.verify(token)
        revoked_at = await self._revocations.revoked_at(verified.principal.user_id)
        # The whole revocation second is refused: a token of that second may predate the revocation.
        if revoked_at is not None and verified.issued_at <= revoked_at:
            raise UserRevokedError
        return verified.principal
