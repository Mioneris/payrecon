"""Unit of Work port.

The use case owns the transaction boundary explicitly::

    async with self.uow:
        order = await self.orders.get(order_id, for_update=True)
        order.cancel(...)
        await self.orders.save(order)
        await self.outbox.add(order.pull_events())

Commit happens on a clean exit, rollback on any exception. Nothing external (HTTP, S3, broker) runs inside.
"""

from types import TracebackType
from typing import Protocol, Self


class UnitOfWork(Protocol):
    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
