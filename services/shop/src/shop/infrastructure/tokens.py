"""Access tokens of the demo sign-in, signed by the kit's ``TokenIssuer``."""

import uuid
from datetime import timedelta

from kit.auth.tokens import TokenIssuer
from kit.authz import Principal
from kit.ids import Clock
from shop.application.views import IssuedToken


class KitAccessTokens:
    """A customer's token: ``sub`` is the customer, no staff access; it lives ``ttl`` from the moment of issue."""

    def __init__(self, issuer: TokenIssuer, clock: Clock, *, ttl: timedelta) -> None:
        self._issuer = issuer
        self._clock = clock
        self._ttl = ttl

    def issue(self, customer_id: uuid.UUID) -> IssuedToken:
        token = self._issuer.issue(Principal(user_id=customer_id), now=self._clock.now(), ttl=self._ttl)
        return IssuedToken(access_token=token, expires_in=int(self._ttl.total_seconds()))
