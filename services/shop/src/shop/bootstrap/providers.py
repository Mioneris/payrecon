"""dishka providers of the service."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta

import httpx2
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType] - dishka overloads leave classmethod generics unknown
)

from kit.auth.authenticator import Authenticator
from kit.auth.revocation import NoRevocations, RevocationList
from kit.auth.tokens import TokenIssuer, TokenVerifier
from kit.http.client import create_http_client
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
    PaymentOperator,
    ProductQueries,
    ProductRepository,
    TopUpQueries,
    TopUpRepository,
    WebhookJournal,
)
from shop.application.use_cases.commands import (
    CreateTopUp,
    DemoLogin,
    PayOrder,
    PlaceOrder,
    ReceiveOperatorWebhook,
    SettleTopUp,
)
from shop.application.use_cases.queries import (
    GetAccount,
    GetOrder,
    GetTopUp,
    ListDemoCustomers,
    ListLedgerEntries,
    ListOrders,
    ListProducts,
    ListTopUps,
)
from shop.bootstrap.settings import DemoAuthSettings, OperatorSettings, OperatorWebhookSettings
from shop.infrastructure.operator import PaymockOperator
from shop.infrastructure.queries import (
    SqlAccountQueries,
    SqlCustomerQueries,
    SqlLedgerQueries,
    SqlOrderQueries,
    SqlProductQueries,
    SqlTopUpQueries,
)
from shop.infrastructure.repositories import (
    SqlAccountRepository,
    SqlLedgerRepository,
    SqlOrderRepository,
    SqlProductRepository,
    SqlTopUpRepository,
    SqlWebhookJournal,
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


class OperatorProvider(Provider):
    """The payment operator: one HTTP client for the life of the process, closed with the container.

    ``webhook`` is the secret of the operator's webhook, given only to the role that receives it.
    """

    scope = Scope.APP

    def __init__(self, settings: OperatorSettings, service: str, webhook: OperatorWebhookSettings | None) -> None:
        super().__init__()
        self._settings = settings
        self._service = service
        self._webhook = webhook

    @provide
    async def http_client(self) -> AsyncIterator[httpx2.AsyncClient]:
        client = create_http_client(
            service=self._service,
            timeout_s=self._settings.timeout_s,
            connect_timeout_s=self._settings.connect_timeout_s,
        )
        try:
            yield client
        finally:
            await client.aclose()

    @provide
    def operator(self, client: httpx2.AsyncClient, clock: Clock) -> PaymentOperator:
        return PaymockOperator(
            client=client,
            base_url=str(self._settings.api_url),
            api_key=self._settings.api_key.get_secret_value(),
            webhook_secret=self._webhook.webhook_secret.get_secret_value() if self._webhook is not None else None,
            clock=clock,
        )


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
    top_ups = provide(SqlTopUpRepository, provides=TopUpRepository)
    top_up_queries = provide(SqlTopUpQueries, provides=TopUpQueries)
    webhook_journal = provide(SqlWebhookJournal, provides=WebhookJournal)


class HttpUseCasesProvider(Provider):
    """Use cases of HTTP entries: those of a customer read the actor from ``CurrentPrincipal``.

    ``SettleTopUp`` is a step of the operator's webhook, not an entry: it runs in the webhook's unit of work.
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
    create_top_up = provide(CreateTopUp)
    get_top_up = provide(GetTopUp)
    list_top_ups = provide(ListTopUps)
    settle_top_up = provide(SettleTopUp)
    receive_operator_webhook = provide(ReceiveOperatorWebhook)
