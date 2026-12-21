"""Worker middlewares: the business flow in logs, and retries that are not mistaken for duplicates.

Taskiq acknowledges a task to NATS even when it failed, so JetStream never redelivers a failed task; retrying is up
to a middleware. Taskiq's own retry middleware re-sends the task with the same labels at once — the same
``Nats-Msg-Id`` included, so JetStream would drop the retry as a duplicate inside its window. Here every retry
waits its pause and goes out under a message id of its own: ``<original id>:attempt-<n>``.

The pause runs on the worker before the failed delivery is acknowledged. The tasks consumer's ``ack_wait`` is longer
than the longest pause, so the server does not redeliver the original meanwhile; if the worker dies during the pause,
the unacknowledged original is redelivered — the task is idempotent (it checks the aggregate's state first), a repeat
is harmless.
"""

import asyncio
import logging
from typing import Any

from nats.js.api import Header
from taskiq import TaskiqMessage, TaskiqMiddleware, TaskiqResult
from taskiq.kicker import AsyncKicker

from kit.logging import bind_correlation_id
from kit.scheduling.policy import TaskRetryPolicy

logger = logging.getLogger(__name__)

CORRELATION_LABEL = "correlation_id"
# 1 for the scheduled run, 2 for the first retry, ...
ATTEMPT_LABEL = "attempt"
# Message id of the scheduled run; retries derive theirs from it.
ORIGIN_LABEL = "origin_msg_id"


class TaskContextMiddleware(TaskiqMiddleware):
    def pre_execute(self, message: TaskiqMessage) -> TaskiqMessage:
        correlation_id = message.labels.get(CORRELATION_LABEL)
        bind_correlation_id(str(correlation_id) if correlation_id else None)
        return message


class TaskRetryMiddleware(TaskiqMiddleware):
    def __init__(self, policy: TaskRetryPolicy) -> None:
        super().__init__()
        self._policy = policy

    async def on_error(
        self,
        message: TaskiqMessage,
        result: TaskiqResult[Any],
        exception: BaseException,
    ) -> None:
        del result
        attempt = int(message.labels.get(ATTEMPT_LABEL, 1))
        extra = {"task": message.task_name, "attempt": attempt, "max_attempts": self._policy.max_attempts}
        if attempt >= self._policy.max_attempts:
            logger.error("scheduled action failed for good", exc_info=exception, extra=extra)
            return
        delay = self._policy.delays_s[attempt - 1]
        logger.warning("scheduled action failed, retrying", exc_info=exception, extra=extra | {"retry_in_s": delay})
        await asyncio.sleep(delay)
        labels = dict(message.labels)
        origin = str(labels.setdefault(ORIGIN_LABEL, labels.get(Header.MSG_ID, message.task_id)))
        labels[ATTEMPT_LABEL] = attempt + 1
        labels[Header.MSG_ID] = f"{origin}:attempt-{attempt + 1}"
        kicker: AsyncKicker[Any, Any] = AsyncKicker(task_name=message.task_name, broker=self.broker, labels=labels)
        await kicker.with_task_id(message.task_id).kiq(*message.args, **message.kwargs)
