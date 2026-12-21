"""dishka providers of the service."""

from datetime import timedelta

from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType] - dishka overloads leave classmethod generics unknown
)

from kit.ids import Clock, IdGenerator
from kit.uow import UnitOfWork
from paymock.application.ports import (
    ClientSecrets,
    CurrentMerchant,
    EventLog,
    EventQueries,
    PaymentQueries,
    PaymentRepository,
)
from paymock.application.use_cases.commands import ConfirmPayment, CreatePayment
from paymock.application.use_cases.queries import GetPayment, ListEvents
from paymock.bootstrap.settings import MerchantSettings, PaymentSettings
from paymock.infrastructure.queries import SqlEventQueries, SqlPaymentQueries
from paymock.infrastructure.repositories import SqlEventLog, SqlPaymentRepository
from paymock.infrastructure.secrets import TokenClientSecrets
from paymock.presentation.http.merchant import BearerMerchant, MerchantCredentials


class PersistenceProvider(Provider):
    scope = Scope.REQUEST

    payments = provide(SqlPaymentRepository, provides=PaymentRepository)
    events = provide(SqlEventLog, provides=EventLog)
    payment_queries = provide(SqlPaymentQueries, provides=PaymentQueries)
    event_queries = provide(SqlEventQueries, provides=EventQueries)


class HttpMerchantProvider(Provider):
    """The merchant of a server call: its key in the request against the one configured (B14)."""

    def __init__(self, settings: MerchantSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide(scope=Scope.APP)
    def credentials(self) -> MerchantCredentials:
        return MerchantCredentials.of(self._settings.id, self._settings.api_key.get_secret_value())

    merchant = provide(BearerMerchant, scope=Scope.REQUEST, provides=CurrentMerchant)


class HttpUseCasesProvider(Provider):
    scope = Scope.REQUEST

    def __init__(self, settings: PaymentSettings) -> None:
        super().__init__()
        self._settings = settings

    secrets = provide(TokenClientSecrets, scope=Scope.APP, provides=ClientSecrets)
    confirm_payment = provide(ConfirmPayment)
    get_payment = provide(GetPayment)
    list_events = provide(ListEvents)

    @provide
    def create_payment(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        payments: PaymentRepository,
        merchant: CurrentMerchant,
        secrets: ClientSecrets,
        ids: IdGenerator,
        clock: Clock,
    ) -> CreatePayment:
        return CreatePayment(
            uow=uow,
            payments=payments,
            merchant=merchant,
            secrets=secrets,
            ids=ids,
            clock=clock,
            ttl=timedelta(seconds=self._settings.ttl_s),
        )
