"""Handing a leased delivery to a worker over the Taskiq task stream (the ``DeliveryQueue`` port)."""

import uuid
from datetime import datetime
from typing import Any

from nats.js.api import Header
from taskiq import AsyncTaskiqDecoratedTask

from kit.logging import current_correlation_id
from kit.scheduling.middleware import CORRELATION_LABEL


class TaskiqDeliveryQueue:
    def __init__(self, task: AsyncTaskiqDecoratedTask[..., Any]) -> None:
        self._task = task

    async def enqueue(self, *, delivery_id: uuid.UUID, attempt: int, claimed_at: datetime) -> None:
        # The claim moment is part of the message id: a claim again after an expired lease is a new message, while a
        # repeated kick of the same claim falls into the stream's duplicate window.
        labels = {
            Header.MSG_ID: f"{delivery_id}:{attempt}:{int(claimed_at.timestamp() * 1000)}",
            # One flow per delivery: every attempt of it shares the id in the logs and at the receiver.
            CORRELATION_LABEL: current_correlation_id() or str(delivery_id),
        }
        await self._task.kicker().with_labels(**labels).kiq(delivery_id=str(delivery_id), attempt=attempt)
