"""Composition root: the dishka containers of the service's process roles."""

from collections.abc import Mapping
from typing import Any

from dishka import AsyncContainer, Provider, make_async_container
from dishka.integrations.fastapi import FastapiProvider
from taskiq import AsyncTaskiqDecoratedTask

from kit.errors import AppError
from kit.ioc import DatabaseProvider, RuntimeProvider
from paymock.bootstrap.providers import HttpMerchantProvider, HttpUseCasesProvider, PersistenceProvider, WorkerProvider
from paymock.bootstrap.settings import ApiSettings, Settings, WorkerSettings

SERVICE = "paymock"
# Public path prefix on the shared host; the gateway forwards it unchanged.
API_PREFIX = "/api/paymock"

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
    return make_async_container(
        *_common(settings, "api"),
        HttpMerchantProvider(api.merchant),
        FastapiProvider(),
        HttpUseCasesProvider(api.payment, api.delivery),
    )


def worker_container(
    settings: Settings, worker: WorkerSettings, deliver_task: AsyncTaskiqDecoratedTask[..., Any]
) -> AsyncContainer:
    return make_async_container(*_common(settings, "worker"), WorkerProvider(worker, deliver_task, SERVICE))
