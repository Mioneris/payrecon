"""Composition root: the dishka containers of the service's process roles."""

from collections.abc import Mapping

from dishka import AsyncContainer, Provider, make_async_container
from dishka.integrations.fastapi import FastapiProvider

from kit.errors import AppError
from kit.ioc import DatabaseProvider, HttpPrincipalProvider, InboxProvider, RuntimeProvider
from shop.bootstrap.providers import (
    DemoAuthProvider,
    HttpPanelProvider,
    HttpUseCasesProvider,
    OperatorProvider,
    PersistenceProvider,
    SettlementProvider,
    WorkerProvider,
)
from shop.bootstrap.settings import ApiSettings, Settings, WorkerSettings
from shop.infrastructure.persistence.models import INBOX

SERVICE = "shop"
# Public path prefix on the shared host; the gateway forwards it unchanged.
API_PREFIX = "/api/shop"

# Constraint name -> domain error. Every invariant the database guards is checked by the domain first, so no
# violation is expected here; one that happens anyway is a defect and stays 500 on purpose.
CONSTRAINT_ERRORS: Mapping[str, type[AppError]] = {}


def _common(settings: Settings, role: str) -> list[Provider]:
    return [
        RuntimeProvider(),
        DatabaseProvider(settings.postgres, application_name=f"{SERVICE}-{role}", constraint_errors=CONSTRAINT_ERRORS),
        PersistenceProvider(),
    ]


def http_container(settings: Settings, api: ApiSettings) -> AsyncContainer:
    # The kit's AuthProvider is not used: it verifies with configured public keys against Redis, while the shop
    # signs its own tokens with the key from its environment and revokes nothing (D-0013, D-0043).
    return make_async_container(
        *_common(settings, "api"),
        DemoAuthProvider(api.demo_auth),
        OperatorProvider(api.operator, SERVICE, api.operator_webhook),
        InboxProvider(INBOX),
        HttpPrincipalProvider(),
        HttpPanelProvider(api.panel),
        FastapiProvider(),
        SettlementProvider(api.reconciliation),
        HttpUseCasesProvider(),
    )


def worker_container(settings: Settings, worker: WorkerSettings) -> AsyncContainer:
    # No secret of the operator's webhook: the worker reads the feed, it never takes a webhook.
    return make_async_container(
        *_common(settings, "worker"),
        OperatorProvider(worker.operator, SERVICE, None),
        SettlementProvider(worker.reconciliation),
        WorkerProvider(worker.inbox),
    )
