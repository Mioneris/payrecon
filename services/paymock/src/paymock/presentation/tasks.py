"""Actions the task worker runs. Registered on the broker the process builds, so the module holds no broker itself.

The scheduler runs the two reconciliations by ``PERIODIC`` (D-0024: the tables are the queue, polled); the delivery
action is kicked by the dispatcher, one per leased delivery.
"""

import uuid
from datetime import timedelta
from typing import Any, Final

from dishka.integrations.taskiq import FromDishka, inject
from taskiq import AsyncBroker, AsyncTaskiqDecoratedTask, ScheduledTask

from kit.scheduling.schedule import every
from paymock.application.use_cases.deliveries import DeliverWebhook, DispatchDueDeliveries
from paymock.application.use_cases.expiry import ExpireOverduePayments

DISPATCH_WEBHOOK_DELIVERIES: Final = "paymock-dispatch-webhook-deliveries"
DELIVER_WEBHOOK: Final = "paymock-deliver-webhook"
EXPIRE_OVERDUE_PAYMENTS: Final = "paymock-expire-overdue-payments"

# Taskiq's least interval is one whole second: a webhook leaves within about a second of its moment, a payment expires
# up to two seconds past its deadline (an assumption for docs).
PERIODIC: Final[list[ScheduledTask]] = [
    every(DISPATCH_WEBHOOK_DELIVERIES, interval=timedelta(seconds=1)),
    every(EXPIRE_OVERDUE_PAYMENTS, interval=timedelta(seconds=2)),
]


def register_tasks(broker: AsyncBroker) -> AsyncTaskiqDecoratedTask[..., Any]:
    """Register the actions; returns the delivery action, which the dispatcher kicks."""

    @inject(patch_module=True)
    async def dispatch_webhook_deliveries(dispatch: FromDishka[DispatchDueDeliveries]) -> None:
        await dispatch()

    @inject(patch_module=True)
    async def deliver_webhook(delivery_id: str, attempt: int, deliver: FromDishka[DeliverWebhook]) -> None:
        await deliver(delivery_id=uuid.UUID(delivery_id), attempt=attempt)

    @inject(patch_module=True)
    async def expire_overdue_payments(expire_overdue: FromDishka[ExpireOverduePayments]) -> None:
        await expire_overdue()

    broker.register_task(dispatch_webhook_deliveries, task_name=DISPATCH_WEBHOOK_DELIVERIES)
    broker.register_task(expire_overdue_payments, task_name=EXPIRE_OVERDUE_PAYMENTS)
    return broker.register_task(deliver_webhook, task_name=DELIVER_WEBHOOK)
