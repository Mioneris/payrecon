"""Structured JSON logs to stdout with request and correlation ids.

``correlation_id`` follows one business flow across processes: HTTP request -> outbox row -> NATS header ->
consumer -> scheduled task. Grepping logs by it reconstructs a saga without a tracing stack.
"""

import json
import logging
import sys
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Final, override

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)

# Attributes every LogRecord has; anything else passed via ``extra=`` is copied into the JSON line.
# ``color_message`` is uvicorn's ANSI-colored duplicate of the message.
_RESERVED: Final = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "taskName", "color_message"}


def current_request_id() -> str | None:
    return _request_id.get()


def current_correlation_id() -> str | None:
    return _correlation_id.get()


@contextmanager
def log_context(*, request_id: str | None = None, correlation_id: str | None = None) -> Generator[None]:
    """Bind ids for the duration of one unit of work (request, message, task) and restore them afterwards."""
    request_token = _request_id.set(request_id)
    correlation_token = _correlation_id.set(correlation_id)
    try:
        yield
    finally:
        _correlation_id.reset(correlation_token)
        _request_id.reset(request_token)


def bind_correlation_id(correlation_id: str | None) -> None:
    """Set the flow id for the rest of the current asyncio task, without restoring it.

    Only for hooks that cannot wrap the work in ``log_context`` (a Taskiq middleware sets it before the task and
    is not called around it). Each message runs in its own asyncio task, so the value dies with it.
    """
    _correlation_id.set(correlation_id)


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    @override
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "service": self._service,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": _request_id.get(),
            "correlation_id": _correlation_id.get(),
        }
        line.update({key: value for key, value in record.__dict__.items() if key not in _RESERVED})
        if record.exc_info:
            line["exception"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False, default=str)


def configure_logging(*, service: str, level: str = "INFO") -> None:
    """Route the root logger to stdout as JSON. Called once by each process entrypoint."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # Framework access logs duplicate our request log line and are not JSON.
    for noisy in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        logging.getLogger(noisy).handlers[:] = []
        logging.getLogger(noisy).propagate = True
