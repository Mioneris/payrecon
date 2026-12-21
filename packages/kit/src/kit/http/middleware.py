"""ASGI middlewares: request ids with one access log line, load shedding, the body limit and the last-resort 500."""

import asyncio
import logging
import time
import uuid
from collections.abc import Collection
from typing import Final

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from kit.http.errors import RequestBodyTooLargeError, body_too_large_response, error_response
from kit.logging import current_request_id, log_context

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER: Final = "x-request-id"
CORRELATION_ID_HEADER: Final = "x-correlation-id"
OVERLOADED_CODE: Final = "overloaded"
TIMEOUT_CODE: Final = "timeout"
OVERLOADED_RETRY_AFTER_S: Final = 1
# Reads are safe to cut before their answer starts; a write may already be committed, so it always runs to the end.
_DEADLINED_METHODS: Final = frozenset({"GET", "HEAD"})


class CorrelationMiddleware:
    """Binds ``request_id`` and ``correlation_id`` for the request and echoes them in response headers.

    A caller may pass its correlation id to continue a flow; otherwise the request starts a new one.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}
        request_id = str(uuid.uuid7())
        correlation_id = headers.get(CORRELATION_ID_HEADER) or request_id
        status = 500
        started = time.perf_counter()

        async def send_with_ids(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", [])
                message["headers"] += [
                    (REQUEST_ID_HEADER.encode(), request_id.encode()),
                    (CORRELATION_ID_HEADER.encode(), correlation_id.encode()),
                ]
            await send(message)

        with log_context(request_id=request_id, correlation_id=correlation_id):
            try:
                await self._app(scope, receive, send_with_ids)
            finally:
                logger.info(
                    "http request",
                    extra={
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    },
                )


class UnhandledErrorMiddleware:
    """Turns an unexpected exception into the 500 contract body and logs it as JSON with the traceback.

    The text of the exception never reaches the client: it may contain SQL, ids or secrets.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        response_started = False

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self._app(scope, receive, tracking_send)
        except Exception:
            logger.exception("unhandled error")
            if response_started:
                raise
            response = error_response(
                500,
                "internal_error",
                "Внутренняя ошибка сервера",
                {"request_id": current_request_id()},
            )
            await response(scope, receive, send)


class OverloadMiddleware:
    """Sheds load at the edge of a worker instead of letting requests queue up.

    Past ``max_in_flight`` requests at once a new one is refused at once: 503 ``overloaded`` with ``Retry-After``.
    A GET or HEAD that has not started its answer within ``read_timeout_s`` gets 504 ``timeout``; an answer that has
    started runs to the end. Writes are counted but never cut off. WebSocket, lifespan and ``exempt_paths`` (the
    probes) pass uncounted, so a busy pod still answers its probes.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_in_flight: int,
        read_timeout_s: float,
        exempt_paths: Collection[str],
    ) -> None:
        self._app = app
        self._max_in_flight = max_in_flight
        self._read_timeout_s = read_timeout_s
        self._exempt_paths = frozenset(exempt_paths)
        self._in_flight = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in self._exempt_paths:
            await self._app(scope, receive, send)
            return
        # The check and the take have no await between them: no other request slips into the gap.
        if self._in_flight >= self._max_in_flight:
            await self._refuse(scope, receive, send)
            return
        self._in_flight += 1
        if scope["method"] in _DEADLINED_METHODS:
            await self._read_with_deadline(scope, receive, send)
            return
        try:
            await self._app(scope, receive, send)
        finally:
            self._in_flight -= 1

    async def _read_with_deadline(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Run a read in its own task and answer 504 if it has not started answering in time.

        A deadline around the call itself is not enough: cancelling a request waits until its database session is
        closed, and SQLAlchemy closes it shielded from cancellation, so on a silent socket the 504 would come as late
        as the socket timeout. The abandoned handler finishes cancelling in the background and keeps its slot until
        then: it still holds a connection.
        """
        answered = False
        started = asyncio.Event()

        async def guarded_send(message: Message) -> None:
            if answered:
                return  # the client already has its 504; a late answer of the abandoned handler goes nowhere
            if message["type"] == "http.response.start":
                started.set()
            await send(message)

        handler = asyncio.ensure_future(self._app(scope, receive, guarded_send))
        handler.add_done_callback(self._settle)
        try:
            if await self._started_in_time(handler, started):
                await handler
                return
            answered = True
            handler.cancel()
            logger.warning("read deadline passed, handler abandoned", extra={"timeout_s": self._read_timeout_s})
            response = error_response(
                504,
                TIMEOUT_CODE,
                "Сервер не успел ответить, повторите запрос",
                {"request_id": current_request_id()},
            )
            await response(scope, receive, send)
        finally:
            # Stops the handler if this request itself is cancelled (a no-op once it has finished). Never a second time
            # after the 504: a repeated cancel would break the shielded close it is waiting for and free its slot early.
            if not answered:
                handler.cancel()

    async def _started_in_time(self, handler: asyncio.Future[None], started: asyncio.Event) -> bool:
        start = asyncio.ensure_future(started.wait())
        try:
            await asyncio.wait((handler, start), timeout=self._read_timeout_s, return_when=asyncio.FIRST_COMPLETED)
        finally:
            start.cancel()
        return handler.done() or started.is_set()

    def _settle(self, handler: asyncio.Future[None]) -> None:
        self._in_flight -= 1
        # Retrieve the outcome of an abandoned handler so asyncio does not log "exception was never retrieved";
        # an error of its own is already logged by the 500 middleware inside.
        if not handler.cancelled():
            handler.exception()

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send) -> None:
        # No log line of its own: under overload it would be one per refused request, and the access line has the 503.
        response = error_response(
            503,
            OVERLOADED_CODE,
            "Сервер перегружен, повторите запрос через секунду",
            {"request_id": current_request_id()},
            {"Retry-After": str(OVERLOADED_RETRY_AFTER_S)},
        )
        await response(scope, receive, send)


class BodyLimitMiddleware:
    """Refuses a request body longer than ``max_body_bytes`` with 413 ``payload_too_large``.

    A declared length past the limit is refused before the application is called, so not one byte is read. Otherwise
    the bytes are counted as the application reads them, whatever length was declared, and the read fails on the part
    that crosses the limit. A body no route reads is never taken into memory and is not counted. WebSocket and
    lifespan pass. The failed read raises inside the route, so the application's error handlers answer it; the refusal
    by the declared length is answered here, so this layer belongs inside the ids and CORS ones.
    """

    def __init__(self, app: ASGIApp, *, max_body_bytes: int) -> None:
        self._app = app
        self._max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        if self._declares_too_much(scope):
            # No log line of its own: the access line has the 413.
            await body_too_large_response(self._max_body_bytes)(scope, receive, send)
            return
        taken = 0

        async def counted_receive() -> Message:
            nonlocal taken
            message = await receive()
            if message["type"] == "http.request":
                taken += len(message.get("body", b""))
                if taken > self._max_body_bytes:
                    raise RequestBodyTooLargeError(self._max_body_bytes)
            return message

        await self._app(scope, counted_receive, send)

    def _declares_too_much(self, scope: Scope) -> bool:
        # A length that is not a plain number is left to the counter: it judges the bytes themselves.
        return any(
            name == b"content-length" and value.isdigit() and int(value) > self._max_body_bytes
            for name, value in scope["headers"]
        )
