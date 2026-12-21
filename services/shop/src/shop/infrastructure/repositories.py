"""Write side: the catalog product an order is placed from, the orders, the accounts and their ledger.

Locking reads take ``FOR NO KEY UPDATE``: it shuts out other changers of the row, but not inserts whose foreign key
names it (their key check takes ``KEY SHARE``) — ids never change, so nothing such rows rely on can move under them.
They also refresh what the session already holds (``populate_existing``): a row read earlier in the same session would
otherwise come back with the columns of that earlier read, not the ones the lock was granted on.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from kit.authz import Scope
from shop.domain.account import Account
from shop.domain.ledger import LedgerEntry
from shop.domain.order import Order
from shop.domain.product import Product
from shop.infrastructure.persistence.mapper import (
    account_to_domain,
    ledger_entry_row,
    order_to_domain,
    order_to_model,
    product_to_domain,
    update_account_model,
    update_order_model,
)
from shop.infrastructure.persistence.models import AccountModel, LedgerEntryModel, OrderModel, ProductModel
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
