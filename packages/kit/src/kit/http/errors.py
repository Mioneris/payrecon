"""One error contract for every response that is not a success.

Body: ``{"code": str, "message": str, "extra": {...}}``. ``code`` is the stable contract, ``message`` is Russian text
for people. Domain/application errors get their status by category, found along the MRO, so a new subclass is
mapped automatically. Framework errors (unknown route, wrong method, invalid input) are normalized to the same body.
"""

import logging
import re
from collections.abc import Mapping
from functools import cache
from typing import Any, Final

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import iter_route_contexts
from pydantic import BaseModel, Field
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import compile_path

from kit.errors import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    RuleViolationError,
    TooManyRequestsError,
    UnauthenticatedError,
    UnavailableError,
    ValidationFailedError,
)
from kit.logging import current_request_id

STATUS_BY_CATEGORY: Final[Mapping[type[AppError], int]] = {
    NotFoundError: 404,
    ConflictError: 409,
    RuleViolationError: 422,
    ValidationFailedError: 422,
    UnauthenticatedError: 401,
    ForbiddenError: 403,
    TooManyRequestsError: 429,
    UnavailableError: 503,
    AppError: 400,
}
PAYLOAD_TOO_LARGE_CODE: Final = "payload_too_large"
OVERLOADED_CODE: Final = "overloaded"
OVERLOADED_RETRY_AFTER_S: Final = 1

logger = logging.getLogger(__name__)


class ErrorBody(BaseModel):
    code: str = Field(description="Стабильный машинный код ошибки — контракт для клиента")
    message: str = Field(description="Текст для человека на русском; клиент локализует по code")
    extra: dict[str, Any] = Field(default_factory=dict[str, Any])


class RequestBodyTooLargeError(StarletteHTTPException):
    """The request body ran past the service's limit while it was being read.

    An ``HTTPException`` on purpose: FastAPI re-raises only that kind from the read of a body, anything else becomes
    its bare 400.
    """

    def __init__(self, max_bytes: int) -> None:
        super().__init__(status_code=413)
        self.max_bytes = max_bytes


def status_for(error_type: type[AppError]) -> int:
    return next(STATUS_BY_CATEGORY[cls] for cls in error_type.__mro__ if cls in STATUS_BY_CATEGORY)


def error_response(
    status: int,
    code: str,
    message: str,
    extra: Mapping[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = ErrorBody(code=code, message=message, extra=dict(extra or {}))
    return JSONResponse(body.model_dump(mode="json"), status_code=status, headers=dict(headers or {}))


def body_too_large_response(max_bytes: int) -> JSONResponse:
    return error_response(413, PAYLOAD_TOO_LARGE_CODE, "Тело запроса слишком большое", {"max_bytes": max_bytes})


def overloaded_response(request_id: str | None) -> JSONResponse:
    """503 ``overloaded``: the server has no capacity for the request now, the client repeats it after a second."""
    return error_response(
        503,
        OVERLOADED_CODE,
        "Сервер перегружен, повторите запрос через секунду",
        {"request_id": request_id},
        {"Retry-After": str(OVERLOADED_RETRY_AFTER_S)},
    )


async def _pool_exhausted(_: Request, exc: Exception) -> JSONResponse:
    # Every connection of this process's database pool stayed busy past POSTGRES_POOL_TIMEOUT_S: the same answer as a
    # refusal at the door (OverloadMiddleware), not a 500. The statement that waited never ran; an earlier committed
    # step of the request stands, and a write is repeated under its idempotency key. Logged, unlike the refusal at the
    # door: the line tells an undersized pool from a full process.
    assert isinstance(exc, PoolTimeoutError)  # noqa: S101 - registered for PoolTimeoutError only
    logger.warning("database pool exhausted", extra={"error_code": OVERLOADED_CODE})
    return overloaded_response(current_request_id())


async def _body_too_large(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestBodyTooLargeError)  # noqa: S101 - registered for RequestBodyTooLargeError only
    return body_too_large_response(exc.max_bytes)


async def _app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - registered for AppError only
    status = status_for(type(exc))
    headers: dict[str, str] = {}
    if status == 401:  # noqa: PLR2004
        headers["WWW-Authenticate"] = "Bearer"
    if isinstance(exc, TooManyRequestsError):
        headers["Retry-After"] = str(exc.retry_after_s)
    if isinstance(exc, UnavailableError):
        # The request was fine and nothing was saved: the client repeats the same request after this many seconds.
        headers["Retry-After"] = str(exc.retry_after_s)
    return error_response(status, exc.code, exc.message, exc.extra, headers)


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101 - registered for RequestValidationError only
    # Every problem, not the first; only JSON-safe keys (``ctx`` may carry exception objects).
    problems = [
        {"loc": list(error.get("loc", ())), "msg": error.get("msg", ""), "type": error.get("type", "")}
        for error in exc.errors()
    ]
    return error_response(
        422,
        ValidationFailedError.code,
        ValidationFailedError.default_message,
        {"errors": problems},
    )


@cache
def _route_methods(app: FastAPI) -> tuple[tuple[re.Pattern[str], frozenset[str]], ...]:
    """Final routes of the app as (path regex, methods), built once on the first 405.

    FastAPI >= 0.137 keeps included routers as a tree, so ``app.routes`` is not a flat list. ``iter_route_contexts``
    is what ``get_openapi`` uses to flatten it; it is not documented, so this is the only place that touches it.
    """
    return tuple(
        (compile_path(context.path)[0], frozenset(context.methods))
        for context in iter_route_contexts(app.routes)
        if context.methods and context.path
    )


def _allowed_methods(request: Request) -> list[str]:
    """All methods of the path.

    Starlette and FastAPI report only the first partially matched route, so GET and POST declared by separate
    decorators would advertise just one of them.
    """
    path = request.scope["path"]
    app: FastAPI = request.app
    return sorted({method for regex, methods in _route_methods(app) if regex.match(path) for method in methods})


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101 - registered for HTTPException only
    if exc.status_code == 404:  # noqa: PLR2004
        return error_response(404, "route_not_found", "Адрес не найден")
    if exc.status_code == 405:  # noqa: PLR2004
        allowed = _allowed_methods(request)
        return error_response(
            405,
            "method_not_allowed",
            "Метод не поддерживается",
            {"allowed": allowed},
            {"Allow": ", ".join(allowed)},
        )
    if exc.status_code == 400:  # noqa: PLR2004
        # FastAPI gives up on a body it cannot decode (not UTF-8) with a bare 400 — malformed input like any other,
        # so it gets the validation contract every route documents, not a status no route declares.
        return error_response(
            422,
            ValidationFailedError.code,
            ValidationFailedError.default_message,
            {"errors": [{"loc": ["body"], "msg": str(exc.detail), "type": "body_unreadable"}]},
        )
    return error_response(exc.status_code, f"http_{exc.status_code}", str(exc.detail), headers=exc.headers)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    # Starlette looks a handler up along the MRO, so this one wins over the HTTPException handler above.
    app.add_exception_handler(RequestBodyTooLargeError, _body_too_large)
    app.add_exception_handler(PoolTimeoutError, _pool_exhausted)


def error_responses(*errors: type[AppError]) -> dict[int | str, dict[str, Any]]:
    """``responses=`` for a route, generated from the errors its use case can raise.

    Validation (422) is always listed: every route with input can fail it, and the client must see the shape.
    """
    codes_by_status: dict[int, list[str]] = {422: [ValidationFailedError.code]}
    for error in errors:
        codes_by_status.setdefault(status_for(error), []).append(error.code)
    return {
        status: {"model": ErrorBody, "description": "Коды: " + ", ".join(sorted(set(codes)))}
        for status, codes in sorted(codes_by_status.items())
    }
