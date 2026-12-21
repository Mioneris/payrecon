"""dishka providers of the service."""

import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Final

import httpx2
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType] - dishka overloads leave classmethod generics unknown
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
    InboxMarks,
    LedgerQueries,
    LedgerRepository,
    OrderQueries,
    OrderRepository,
    PanelAccess,
    PaymentOperator,
    ProductQueries,
    ProductRepository,
    ReconciliationCursor,
    ReconciliationItems,
    ReconciliationQueries,
    ReconciliationRunRepository,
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
    GetReconciliationRun,
    GetTopUp,
    ListDemoCustomers,
    ListLedgerEntries,
    ListOrders,
    ListProducts,
    ListReconciliationItems,
    ListReconciliationRuns,
    ListTopUps,
)
from shop.application.use_cases.reconciliation import (
    PurgeInboxMarks,
    ReconcilePayments,
    ReconciliationPolicy,
    StartReconciliation,
)
from shop.bootstrap.settings import (
    DemoAuthSettings,
    InboxSettings,
    OperatorSettings,
    OperatorWebhookSettings,
    PanelSettings,
    ReconciliationSettings,
)
from shop.infrastructure.inbox import SqlInboxMarks
from shop.infrastructure.operator import PaymockOperator
from shop.infrastructure.queries import (
    SqlAccountQueries,
    SqlCustomerQueries,
    SqlLedgerQueries,
    SqlOrderQueries,
    SqlProductQueries,
    SqlReconciliationQueries,
    SqlTopUpQueries,
)
from shop.infrastructure.repositories import (
    SqlAccountRepository,
    SqlLedgerRepository,
    SqlOrderRepository,
    SqlProductRepository,
    SqlReconciliationCursor,
    SqlReconciliationItems,
    SqlReconciliationRunRepository,
    SqlTopUpRepository,
    SqlWebhookJournal,
)
from shop.infrastructure.tokens import KitAccessTokens
from shop.presentation.http.panel import BearerPanelKey, PanelCredentials

# Hex characters of the public key's SHA-256 that name it: enough to tell keys apart, short in every token header.
_KID_LENGTH: Final = 16


@dataclass(frozen=True, slots=True)
class SigningKey:
    kid: str
    private_key: Ed25519PrivateKey


class DemoAuthProvider(Provider):
    """Signing and checking the demo sign-in's tokens with the key from the environment (D-0043).

    Every worker and replica of the API holds the same key, so any of them accepts a token another issued, and a
    restart keeps tokens valid. The ``kid`` is derived from the public key: a new key refuses the old tokens
    (``kid`` unknown) and the client signs in again. Nothing revokes a token: it stands until it expires.
    """

    scope = Scope.APP

    def __init__(self, settings: DemoAuthSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide
    def signing_key(self) -> SigningKey:
        seed = bytes.fromhex(self._settings.signing_seed.get_secret_value())
        private_key = Ed25519PrivateKey.from_private_bytes(seed)
        public = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        return SigningKey(kid=hashlib.sha256(public).hexdigest()[:_KID_LENGTH], private_key=private_key)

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
    reconciliation_runs = provide(SqlReconciliationRunRepository, provides=ReconciliationRunRepository)
    reconciliation_cursor = provide(SqlReconciliationCursor, provides=ReconciliationCursor)
    reconciliation_items = provide(SqlReconciliationItems, provides=ReconciliationItems)
    reconciliation_queries = provide(SqlReconciliationQueries, provides=ReconciliationQueries)


class SettlementProvider(Provider):
    """The settlement of the operator's reports and the reconciliation, shared by the roles.

    The API (the webhook, the panel's button) and the worker (the schedule) run the same steps (I4, D-0004).
    """

    scope = Scope.REQUEST

    def __init__(self, settings: ReconciliationSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide(scope=Scope.APP)
    def policy(self) -> ReconciliationPolicy:
        return self._settings.policy()

    settle_top_up = provide(SettleTopUp)
    reconcile_payments = provide(ReconcilePayments)


class HttpPanelProvider(Provider):
    """The shop's panel: its key in the request against the one configured (D-0033)."""

    def __init__(self, settings: PanelSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide(scope=Scope.APP)
    def credentials(self) -> PanelCredentials:
        return PanelCredentials.of(self._settings.key.get_secret_value())

    access = provide(BearerPanelKey, scope=Scope.REQUEST, provides=PanelAccess)


class HttpUseCasesProvider(Provider):
    """Use cases of HTTP entries.

    Those of a customer read the actor from ``CurrentPrincipal``, those of the panel check ``PanelAccess``.
    ``SettleTopUp`` and ``ReconcilePayments`` are steps, not entries (``SettlementProvider``).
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
    receive_operator_webhook = provide(ReceiveOperatorWebhook)
    start_reconciliation = provide(StartReconciliation)
    list_reconciliation_runs = provide(ListReconciliationRuns)
    get_reconciliation_run = provide(GetReconciliationRun)
    list_reconciliation_items = provide(ListReconciliationItems)


class WorkerProvider(Provider):
    """The worker's actions: the scheduled reconciliation runs through ``SettlementProvider``; the purge is here."""

    scope = Scope.REQUEST

    def __init__(self, inbox: InboxSettings) -> None:
        super().__init__()
        self._inbox = inbox

    @provide(scope=Scope.APP)
    def inbox_marks(self, sessions: async_sessionmaker[AsyncSession]) -> InboxMarks:
        return SqlInboxMarks(sessions)

    @provide
    def purge_inbox_marks(self, marks: InboxMarks) -> PurgeInboxMarks:
        return PurgeInboxMarks(
            marks, retention=timedelta(days=self._inbox.retention_days), batch=self._inbox.purge_batch
        )
