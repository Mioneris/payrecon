"""Composition root: the dishka containers of the service's process roles."""

from collections.abc import Mapping

from dishka import AsyncContainer, Provider, make_async_container
from dishka.integrations.fastapi import FastapiProvider

from kit.errors import AppError
from kit.ioc import DatabaseProvider, RuntimeProvider
from paymock.bootstrap.providers import HttpMerchantProvider, HttpUseCasesProvider, PersistenceProvider
from paymock.bootstrap.settings import ApiSettings, Settings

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
        HttpUseCasesProvider(api.payment),
    )
