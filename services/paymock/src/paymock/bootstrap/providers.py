"""dishka providers of the service."""

from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx2
from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType] - dishka overloads leave classmethod generics unknown
)
from taskiq import AsyncTaskiqDecoratedTask

from kit.http.client import create_http_client
from kit.ids import Clock, IdGenerator
from kit.uow import UnitOfWork
from paymock.application.ports import (
    ClientSecrets,
    CurrentMerchant,
    DeliveryQueries,
    DeliveryQueue,
    DeliveryRepository,
    EventLog,
    EventQueries,
    FaultRuleQueries,
    FaultRuleRepository,
    PaymentQueries,
    PaymentRepository,
    WebhookSender,
)
from paymock.application.use_cases.commands import ConfirmPayment, CreatePayment
from paymock.application.use_cases.deliveries import (
    LEASE_MARGIN,
    DeliverWebhook,
    DispatchDueDeliveries,
    PlanDeliveries,
    RedeliverEvent,
)
from paymock.application.use_cases.expiry import ExpireOverduePayments, ExpirePayment
from paymock.application.use_cases.faults import CreateFaultRule, DeleteFaultRule, ListDeliveries, ListFaultRules
from paymock.application.use_cases.queries import GetPayment, ListEvents
from paymock.application.views import EventView
from paymock.bootstrap.settings import MerchantSettings, PaymentSettings, WebhookDeliverySettings, WorkerSettings
from paymock.domain.deliveries import RetrySchedule
from paymock.infrastructure.queries import SqlDeliveryQueries, SqlEventQueries, SqlFaultRuleQueries, SqlPaymentQueries
from paymock.infrastructure.repositories import (
    SqlDeliveryRepository,
    SqlEventLog,
    SqlFaultRuleRepository,
    SqlPaymentRepository,
)
from paymock.infrastructure.scheduling import TaskiqDeliveryQueue
from paymock.infrastructure.secrets import TokenClientSecrets
from paymock.infrastructure.webhooks import HttpWebhookSender
from paymock.presentation.http.merchant import BearerMerchant, MerchantCredentials
from paymock.presentation.http.schemas import EventOut


class PersistenceProvider(Provider):
    scope = Scope.REQUEST

    payments = provide(SqlPaymentRepository, provides=PaymentRepository)
    events = provide(SqlEventLog, provides=EventLog)
    payment_queries = provide(SqlPaymentQueries, provides=PaymentQueries)
    event_queries = provide(SqlEventQueries, provides=EventQueries)
    rules = provide(SqlFaultRuleRepository, provides=FaultRuleRepository)
    deliveries = provide(SqlDeliveryRepository, provides=DeliveryRepository)
    rule_queries = provide(SqlFaultRuleQueries, provides=FaultRuleQueries)
    delivery_queries = provide(SqlDeliveryQueries, provides=DeliveryQueries)
    # Every event writes its delivery in its own transaction (D-0024): the API's confirm and the worker's expiry.
    plan_deliveries = provide(PlanDeliveries)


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

    def __init__(self, settings: PaymentSettings, delivery: WebhookDeliverySettings) -> None:
        super().__init__()
        self._settings = settings
        self._delivery = delivery

    secrets = provide(TokenClientSecrets, scope=Scope.APP, provides=ClientSecrets)
    confirm_payment = provide(ConfirmPayment)
    get_payment = provide(GetPayment)
    list_events = provide(ListEvents)
    create_fault_rule = provide(CreateFaultRule)
    delete_fault_rule = provide(DeleteFaultRule)
    list_fault_rules = provide(ListFaultRules)
    list_deliveries = provide(ListDeliveries)
    redeliver_event = provide(RedeliverEvent)

    @provide(scope=Scope.APP)
    def retry_schedule(self) -> RetrySchedule:
        # The journal shows ``max_attempts`` of the schedule the worker runs: one setting for both roles.
        return self._delivery.schedule()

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


def _event_body(event: EventView) -> bytes:
    # The feed row's form, byte for byte the serializer of ``GET /events`` (I4): one shape for both channels.
    return EventOut.of(event).model_dump_json().encode()


class WorkerProvider(Provider):
    """The worker's actions: dispatch, send, expire. The HTTP client lives as long as the process."""

    scope = Scope.REQUEST

    def __init__(
        self, settings: WorkerSettings, deliver_task: AsyncTaskiqDecoratedTask[..., Any], service: str
    ) -> None:
        super().__init__()
        self._settings = settings
        self._deliver_task = deliver_task
        self._service = service

    @provide(scope=Scope.APP)
    async def http_client(self) -> AsyncIterator[httpx2.AsyncClient]:
        client = create_http_client(
            service=self._service,
            timeout_s=self._settings.delivery.timeout_s,
            connect_timeout_s=self._settings.delivery.connect_timeout_s,
        )
        try:
            yield client
        finally:
            await client.aclose()

    @provide(scope=Scope.APP)
    def sender(self, client: httpx2.AsyncClient, clock: Clock) -> WebhookSender:
        return HttpWebhookSender(
            client=client,
            url=str(self._settings.webhook.url),
            secret=self._settings.webhook.secret.get_secret_value(),
            serialize=_event_body,
            clock=clock,
        )

    @provide(scope=Scope.APP)
    def queue(self) -> DeliveryQueue:
        return TaskiqDeliveryQueue(self._deliver_task)

    @provide(scope=Scope.APP)
    def retry_schedule(self) -> RetrySchedule:
        return self._settings.delivery.schedule()

    @provide
    def dispatch(
        self, uow: UnitOfWork, deliveries: DeliveryRepository, queue: DeliveryQueue, clock: Clock
    ) -> DispatchDueDeliveries:
        # A lease outlives the longest attempt, so a slow send is not claimed again while it runs.
        lease = (
            timedelta(seconds=self._settings.delivery.connect_timeout_s + self._settings.delivery.timeout_s)
            + LEASE_MARGIN
        )
        return DispatchDueDeliveries(uow=uow, deliveries=deliveries, queue=queue, clock=clock, lease=lease)

    deliver = provide(DeliverWebhook)
    expire_payment = provide(ExpirePayment)
    expire_overdue = provide(ExpireOverduePayments)
