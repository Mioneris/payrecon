"""Actions the task worker runs. Registered on the broker the process builds, so the module holds no broker itself.

The scheduler kicks both by ``periodic``: the reconciliation with the operator's feed (R3) and the purge of the inbox
marks (D-0030). The schedule is a function of the settings, not a constant: the intervals come from the environment
(the qa stand narrows them). Every name it kicks is a task ``register_tasks`` registers.
"""

from datetime import timedelta
from typing import Final

from dishka.integrations.taskiq import FromDishka, inject
from taskiq import AsyncBroker, ScheduledTask

from kit.scheduling.schedule import every
from shop.application.use_cases.reconciliation import PurgeInboxMarks, ReconcilePayments
from shop.domain.reconciliation import ReconciliationTrigger

RECONCILE_PAYMENTS: Final = "shop-reconcile-payments"
PURGE_INBOX: Final = "shop-purge-inbox"


def periodic(*, reconcile_every: timedelta, purge_every: timedelta) -> list[ScheduledTask]:
    return [
        every(RECONCILE_PAYMENTS, interval=reconcile_every),
        every(PURGE_INBOX, interval=purge_every),
    ]


def register_tasks(broker: AsyncBroker) -> None:
    @inject(patch_module=True)
    async def reconcile_payments(reconcile: FromDishka[ReconcilePayments]) -> None:
        await reconcile(ReconciliationTrigger.SCHEDULE)

    @inject(patch_module=True)
    async def purge_inbox(purge: FromDishka[PurgeInboxMarks]) -> None:
        await purge()

    broker.register_task(reconcile_payments, task_name=RECONCILE_PAYMENTS)
    broker.register_task(purge_inbox, task_name=PURGE_INBOX)
