"""HTTP application of the service."""

from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager

from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from kit.db.readiness import DatabaseReadiness
from kit.http.app import create_http_app
from kit.http.health import ReadinessCheck
from kit.logging import configure_logging
from shop.bootstrap.container import API_PREFIX, SERVICE, http_container
from shop.bootstrap.settings import ApiSettings, Settings, load_api_settings, load_settings
from shop.presentation.http import account, demo, orders, products, reconciliation, top_ups, webhooks


def create_app_from_env() -> FastAPI:
    """The factory uvicorn calls in each worker: a worker is spawned, nothing of the parent process carries over."""
    settings = load_settings()
    configure_logging(service=f"{SERVICE}-api", level=settings.logging.level)
    return create_app(settings, load_api_settings())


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
    routers = (
        demo.router,
        products.router,
        orders.router,
        account.router,
        top_ups.router,
        webhooks.router,
        reconciliation.router,
    )
    for router in routers:
        app.include_router(router, prefix=f"{API_PREFIX}/v1")
    setup_dishka(container, app)
    return app
