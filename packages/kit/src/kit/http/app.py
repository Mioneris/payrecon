"""FastAPI application factory with the kit's edge already installed.

A service adds its routers and dishka container; everything a client or a probe observes on every route
(error contract, ids, health, CORS, load shedding, the body limit) is identical across services.

Every service lives under its own prefix on the shared host: ``/api/<svc>``. The gateway forwards the path unchanged
(an HTTPRoute ``PathPrefix`` match without a rewrite filter), so the service serves the prefix itself: health,
readiness and the OpenAPI schema sit under it here, and versioned routers are mounted under ``<prefix>/v1`` by the
service. An explicit router prefix is used rather than ``root_path``, whose meaning is "a proxy stripped this".
"""

import re
from typing import Final

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.types import Lifespan

from kit.http.errors import install_error_handlers
from kit.http.health import ReadinessChecks, health_router
from kit.http.middleware import (
    BodyLimitMiddleware,
    CorrelationMiddleware,
    OverloadMiddleware,
    UnhandledErrorMiddleware,
)
from kit.settings import HttpSettings

_PREFIX: Final = re.compile(r"^(/[a-z0-9][a-z0-9-]*)+$")


def create_http_app(  # noqa: PLR0913 - keyword-only: every argument is named at the call site
    *,
    title: str,
    version: str,
    path_prefix: str,
    http: HttpSettings,
    readiness: ReadinessChecks,
    lifespan: Lifespan[FastAPI] | None = None,
) -> FastAPI:
    if not _PREFIX.fullmatch(path_prefix):
        msg = f"path prefix must look like /api/<service>, got {path_prefix!r}"
        raise ValueError(msg)
    app = FastAPI(
        title=title,
        version=version,
        lifespan=lifespan,
        debug=False,
        openapi_url=f"{path_prefix}/openapi.json",
        docs_url=f"{path_prefix}/docs",
        redoc_url=None,
    )
    install_error_handlers(app)
    app.include_router(health_router(readiness), prefix=path_prefix)
    # Added last = outermost. The body limit is added first, inside the ids and CORS layers: the refusal it answers
    # itself, by the declared length, carries their headers like any other answer.
    app.add_middleware(BodyLimitMiddleware, max_body_bytes=http.max_body_bytes)
    # Ids are bound outside the 500 handler, so its error line carries them.
    app.add_middleware(UnhandledErrorMiddleware)
    # Inside CORS so a refusal carries CORS headers and the browser lets the client read it; outside the 500 handler
    # so a request it has abandoned is cancelled, not turned into a 500.
    app.add_middleware(
        OverloadMiddleware,
        max_in_flight=http.max_in_flight,
        read_timeout_s=http.read_timeout_s,
        exempt_paths=(f"{path_prefix}/health", f"{path_prefix}/ready"),
    )
    if http.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=http.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["x-request-id", "x-correlation-id"],
        )
    app.add_middleware(CorrelationMiddleware)
    return app
