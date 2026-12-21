"""HTTP application of the service."""

from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager

from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from kit.db.readiness import DatabaseReadiness
from kit.http.app import create_http_app
from kit.http.health import ReadinessCheck
from paymock.bootstrap.container import API_PREFIX, SERVICE, http_container
from paymock.bootstrap.settings import ApiSettings, Settings
from paymock.presentation.http import deliveries, events, faults, payments


def create_app(settings: Settings, api: ApiSettings) -> FastAPI:
    container = http_container(settings, api)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            await container.close()

    async def readiness() -> Sequence[ReadinessCheck]:
        return [await container.get(DatabaseReadiness)]

    app = create_http_app(
        title=SERVICE,
        version="0.1.0",
        path_prefix=API_PREFIX,
        http=api.http,
        readiness=readiness,
        lifespan=lifespan,
    )
    for router in (payments.router, events.router, faults.router, deliveries.router):
        app.include_router(router, prefix=f"{API_PREFIX}/v1")
    setup_dishka(container, app)
    return app
