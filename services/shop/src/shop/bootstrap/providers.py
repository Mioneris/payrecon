"""dishka providers of the service."""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType] - dishka overloads leave classmethod generics unknown
)

from kit.auth.authenticator import Authenticator
from kit.auth.revocation import NoRevocations, RevocationList
from kit.auth.tokens import TokenIssuer, TokenVerifier
from kit.ids import Clock
from shop.application.ports import (
    AccessTokens,
    AccountQueries,
    AccountRepository,
    CustomerQueries,
    LedgerQueries,
    LedgerRepository,
    OrderQueries,
    OrderRepository,
    ProductQueries,
    ProductRepository,
)
from shop.application.use_cases.commands import DemoLogin, PayOrder, PlaceOrder
from shop.application.use_cases.queries import (
    GetAccount,
    GetOrder,
    ListDemoCustomers,
    ListLedgerEntries,
    ListOrders,
    ListProducts,
)
from shop.bootstrap.settings import DemoAuthSettings
from shop.infrastructure.queries import (
    SqlAccountQueries,
    SqlCustomerQueries,
    SqlLedgerQueries,
    SqlOrderQueries,
    SqlProductQueries,
)
from shop.infrastructure.repositories import (
    SqlAccountRepository,
    SqlLedgerRepository,
    SqlOrderRepository,
    SqlProductRepository,
)
from shop.infrastructure.tokens import KitAccessTokens


@dataclass(frozen=True, slots=True)
class SigningKey:
    kid: str
    private_key: Ed25519PrivateKey


class DemoAuthProvider(Provider):
    """Signing and checking the demo sign-in's tokens with one key that lives only in this process (D-0013).

    The key is made once per process, so a restart of the API refuses every token issued before it (``kid``
    unknown): the client signs in again. That also means one API replica. Nothing revokes a token: it stands until
    it expires.
    """

    scope = Scope.APP

    def __init__(self, settings: DemoAuthSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide
    def signing_key(self) -> SigningKey:
        return SigningKey(kid=uuid.uuid4().hex, private_key=Ed25519PrivateKey.generate())

    @provide
    def issuer(self, key: SigningKey) -> TokenIssuer:
        return TokenIssuer(key.private_key, kid=key.kid, issuer=self._settings.issuer, audience=self._settings.audience)

    @provide
    def verifier(self, key: SigningKey) -> TokenVerifier:
        return TokenVerifier(
            {key.kid: key.private_key.public_key()},
            issuer=self._settings.issuer,
            audience=self._settings.audience,
            leeway=timedelta(seconds=self._settings.leeway_s),
        )

    @provide
    def access_tokens(self, issuer: TokenIssuer, clock: Clock) -> AccessTokens:
        return KitAccessTokens(issuer, clock, ttl=timedelta(seconds=self._settings.token_ttl_s))

    revocations = provide(NoRevocations, provides=RevocationList)
    authenticator = provide(Authenticator)


class PersistenceProvider(Provider):
    scope = Scope.REQUEST

    products = provide(SqlProductRepository, provides=ProductRepository)
    orders = provide(SqlOrderRepository, provides=OrderRepository)
    accounts = provide(SqlAccountRepository, provides=AccountRepository)
    ledger = provide(SqlLedgerRepository, provides=LedgerRepository)
    order_queries = provide(SqlOrderQueries, provides=OrderQueries)
    product_queries = provide(SqlProductQueries, provides=ProductQueries)
    customer_queries = provide(SqlCustomerQueries, provides=CustomerQueries)
    account_queries = provide(SqlAccountQueries, provides=AccountQueries)
    ledger_queries = provide(SqlLedgerQueries, provides=LedgerQueries)


class HttpUseCasesProvider(Provider):
    """Use cases of HTTP entries: those of a customer read the actor from ``CurrentPrincipal``.

    ``CreditTopUp`` is not here: it has no HTTP entry, receiving top-ups registers it where it is called from.
    """

    scope = Scope.REQUEST

    demo_login = provide(DemoLogin)
    list_demo_customers = provide(ListDemoCustomers)
    list_products = provide(ListProducts)
    place_order = provide(PlaceOrder)
    get_order = provide(GetOrder)
    list_orders = provide(ListOrders)
    pay_order = provide(PayOrder)
    get_account = provide(GetAccount)
    list_ledger_entries = provide(ListLedgerEntries)
