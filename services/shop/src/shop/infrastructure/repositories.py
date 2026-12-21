"""Write side: catalog, orders, accounts and their ledger, top-ups, the webhook's journal, the reconciliation.

The reconciliation keeps its runs, their items and the cursor in the operator's feed.

Locking reads take ``FOR NO KEY UPDATE``: it shuts out other changers of the row, but not inserts whose foreign key
names it (their key check takes ``KEY SHARE``) — ids never change, so nothing such rows rely on can move under them.
They also refresh what the session already holds (``populate_existing``): a row read earlier in the same session would
otherwise come back with the columns of that earlier read, not the ones the lock was granted on.
"""

import uuid
from datetime import datetime
from typing import Final

from sqlalchemy import Select, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from kit.authz import Scope
from shop.application.ports import ReconciliationItemEntry, WebhookJournalEntry
from shop.domain.account import Account
from shop.domain.ledger import LedgerEntry
from shop.domain.order import Order
from shop.domain.product import Product
from shop.domain.reconciliation import ReconciliationRun, ReconciliationStatus
from shop.domain.top_up import TopUp
from shop.infrastructure.persistence.mapper import (
    account_to_domain,
    ledger_entry_row,
    order_to_domain,
    order_to_model,
    product_to_domain,
    reconciliation_item_to_model,
    reconciliation_run_to_domain,
    reconciliation_run_to_model,
    top_up_row,
    top_up_to_domain,
    update_account_model,
    update_order_model,
    update_reconciliation_run_model,
    update_top_up_model,
    webhook_event_to_model,
)
from shop.infrastructure.persistence.models import (
    AccountModel,
    LedgerEntryModel,
    OrderModel,
    ProductModel,
    ReconciliationCursorModel,
    ReconciliationRunModel,
    TopUpModel,
)
from shop.infrastructure.persistence.visibility import visible


class SqlProductRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, product_id: uuid.UUID) -> Product | None:
        # No lock: the catalog is a seed nothing changes, so the price read is the price the order keeps.
        model = await self._session.scalar(select(ProductModel).where(ProductModel.id == product_id))
        return product_to_domain(model) if model is not None else None


class SqlOrderRepository:
    """One per unit of work. ``save`` writes onto the row ``get`` loaded, so the order must come from ``get``."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._loaded: dict[uuid.UUID, OrderModel] = {}

    async def get(self, order_id: uuid.UUID, scope: Scope, *, for_update: bool = False) -> Order | None:
        # The scope is part of the same WHERE: someone else's order is neither returned nor locked, so waiting for its
        # owner's change cannot tell a stranger that it exists.
        statement = select(OrderModel).where(OrderModel.id == order_id, visible(scope))
        if for_update:
            statement = statement.with_for_update(of=OrderModel, key_share=True).execution_options(
                populate_existing=True
            )
        model = await self._session.scalar(statement)
        if model is None:
            return None
        self._loaded[model.id] = model
        return order_to_domain(model)

    async def add(self, order: Order) -> None:
        model = order_to_model(order)
        self._session.add(model)
        self._loaded[order.id] = model

    async def save(self, order: Order) -> None:
        model = self._loaded.get(order.id)
        if model is None:
            msg = f"order {order.id} was not loaded by this repository"
            raise RuntimeError(msg)
        update_order_model(order, model)


class SqlAccountRepository:
    """One per unit of work. ``save`` writes onto the row ``get_for_customer`` loaded."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._loaded: dict[uuid.UUID, AccountModel] = {}

    async def get_for_customer(self, customer_id: uuid.UUID, *, for_update: bool = False) -> Account | None:
        # By the owner, not by id: the account is the actor's by construction, so there is nobody else's to reach.
        statement = select(AccountModel).where(AccountModel.customer_id == customer_id)
        if for_update:
            statement = statement.with_for_update(of=AccountModel, key_share=True).execution_options(
                populate_existing=True
            )
        model = await self._session.scalar(statement)
        if model is None:
            return None
        self._loaded[model.id] = model
        return account_to_domain(model)

    async def save(self, account: Account) -> None:
        model = self._loaded.get(account.id)
        if model is None:
            msg = f"account {account.id} was not loaded by this repository"
            raise RuntimeError(msg)
        update_account_model(account, model)


class SqlLedgerRepository:
    """Insert only: an entry is never changed or removed, so the repository offers nothing that would."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, entry: LedgerEntry) -> None:
        self._session.add(LedgerEntryModel(**ledger_entry_row(entry)))

    async def add_if_absent(self, entry: LedgerEntry) -> bool:
        # ON CONFLICT on the top-up: a credit of a top-up already stored yields to it instead of failing the unit of
        # work. Only top-up credits come here — an order debit's key is held by the account and order locks.
        stored = await self._session.scalar(
            insert(LedgerEntryModel)
            .values(ledger_entry_row(entry))
            .on_conflict_do_nothing(index_elements=[LedgerEntryModel.top_up_id])
            .returning(LedgerEntryModel.id)
        )
        return stored is not None


class SqlTopUpRepository:
    """One per unit of work. ``save`` writes onto the row ``get`` loaded, so the top-up must come from ``get``."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._loaded: dict[uuid.UUID, TopUpModel] = {}

    async def add_if_absent(self, top_up: TopUp) -> bool:
        # ON CONFLICT on the customer's key: a parallel request with the same key waits on the unique index until the
        # first commits, then yields to its row instead of failing the unit of work.
        stored = await self._session.scalar(
            insert(TopUpModel)
            .values(top_up_row(top_up))
            .on_conflict_do_nothing(constraint="uq_top_ups_customer_id_idempotency_key")
            .returning(TopUpModel.id)
        )
        return stored is not None

    async def get_by_key(self, customer_id: uuid.UUID, idempotency_key: str) -> TopUp | None:
        # Served by uq_top_ups_customer_id_idempotency_key.
        model = await self._session.scalar(
            select(TopUpModel).where(
                TopUpModel.customer_id == customer_id, TopUpModel.idempotency_key == idempotency_key
            )
        )
        return top_up_to_domain(model) if model is not None else None

    async def get(self, top_up_id: uuid.UUID, *, for_update: bool = False) -> TopUp | None:
        statement = select(TopUpModel).where(TopUpModel.id == top_up_id)
        if for_update:
            statement = statement.with_for_update(of=TopUpModel, key_share=True).execution_options(
                populate_existing=True
            )
        model = await self._session.scalar(statement)
        if model is None:
            return None
        self._loaded[model.id] = model
        return top_up_to_domain(model)

    async def save(self, top_up: TopUp) -> None:
        model = self._loaded.get(top_up.id)
        if model is None:
            msg = f"top-up {top_up.id} was not loaded by this repository"
            raise RuntimeError(msg)
        update_top_up_model(top_up, model)


class SqlWebhookJournal:
    """Insert only, on the unit of work's session: the row commits or rolls back with what it records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, entry: WebhookJournalEntry) -> None:
        self._session.add(webhook_event_to_model(entry))


class SqlReconciliationRunRepository:
    """One per unit of work. ``save`` writes onto the row ``get``, ``get_running`` or ``add`` holds."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._loaded: dict[uuid.UUID, ReconciliationRunModel] = {}

    async def add(self, run: ReconciliationRun) -> None:
        model = reconciliation_run_to_model(run)
        self._session.add(model)
        self._loaded[run.id] = model

    async def get(self, run_id: uuid.UUID, *, for_update: bool = False) -> ReconciliationRun | None:
        statement = select(ReconciliationRunModel).where(ReconciliationRunModel.id == run_id)
        return await self._one(statement, for_update=for_update)

    async def get_running(self, *, for_update: bool = False) -> ReconciliationRun | None:
        # Served by uq_reconciliation_runs_running: at most one row matches.
        statement = select(ReconciliationRunModel).where(ReconciliationRunModel.status == ReconciliationStatus.RUNNING)
        return await self._one(statement, for_update=for_update)

    async def save(self, run: ReconciliationRun) -> None:
        model = self._loaded.get(run.id)
        if model is None:
            msg = f"reconciliation run {run.id} was not loaded by this repository"
            raise RuntimeError(msg)
        update_reconciliation_run_model(run, model)

    async def _one(
        self, statement: Select[tuple[ReconciliationRunModel]], *, for_update: bool
    ) -> ReconciliationRun | None:
        if for_update:
            statement = statement.with_for_update(of=ReconciliationRunModel, key_share=True).execution_options(
                populate_existing=True
            )
        model = await self._session.scalar(statement)
        if model is None:
            return None
        self._loaded[model.id] = model
        return reconciliation_run_to_domain(model)


# The cursor's one row (CHECK id = 1).
_CURSOR_ID: Final = 1


class SqlReconciliationCursor:
    """The cursor's row, made at 0 on first use: the revision inserts no data."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock(self) -> int:
        # A concurrent first use waits on the primary key until the other transaction ends, then does nothing.
        await self._session.execute(
            insert(ReconciliationCursorModel)
            .values(id=_CURSOR_ID, position=0, updated_at=func.now())
            .on_conflict_do_nothing(index_elements=[ReconciliationCursorModel.id])
        )
        position = await self._session.scalar(
            select(ReconciliationCursorModel.position)
            .where(ReconciliationCursorModel.id == _CURSOR_ID)
            .with_for_update(key_share=True)
        )
        if position is None:
            msg = "the reconciliation cursor row is missing after its insert"
            raise RuntimeError(msg)
        return position

    async def move(self, position: int, *, now: datetime) -> None:
        await self._session.execute(
            update(ReconciliationCursorModel)
            .where(ReconciliationCursorModel.id == _CURSOR_ID)
            .values(position=position, updated_at=now)
        )


class SqlReconciliationItems:
    """Insert only, on the unit of work's session: the row commits or rolls back with the event's settlement."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, item: ReconciliationItemEntry) -> None:
        self._session.add(reconciliation_item_to_model(item))
