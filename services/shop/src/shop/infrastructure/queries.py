"""Read side of the shop: views for the client, offset pages by id (D-0018).

The catalog and the customers go by id ascending, a customer's orders, ledger entries and top-ups newest first
(UUIDv7 ids are time-ordered). The id is unique, so the order is stable without a second key. ``count`` has the
``WHERE`` and ``JOIN`` of ``list`` and no ``ORDER BY``, ``LIMIT`` or ``OFFSET``. The panel's runs go by their start,
newest first, with the id behind it; a run's items in the order they were written (id ascending).
"""

import uuid

from sqlalchemy import ColumnElement, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from kit.authz import Scope
from kit.pagination import OffsetPageRequest
from shop.application.views import (
    AccountView,
    CustomerView,
    LedgerEntryView,
    OrderView,
    ProductView,
    ReconciliationItemView,
    ReconciliationRunView,
    TopUpView,
)
from shop.domain.reconciliation import ReconciliationAction
from shop.infrastructure.persistence.mapper import (
    ledger_entry_to_domain,
    order_to_domain,
    product_to_domain,
    reconciliation_item_view,
    reconciliation_run_to_domain,
    top_up_to_domain,
)
from shop.infrastructure.persistence.models import (
    AccountModel,
    CustomerModel,
    LedgerEntryModel,
    OrderModel,
    ProductModel,
    ReconciliationItemModel,
    ReconciliationRunModel,
    TopUpModel,
)
from shop.infrastructure.persistence.visibility import visible


class SqlOrderQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, order_id: uuid.UUID, scope: Scope) -> OrderView | None:
        model = await self._session.scalar(select(OrderModel).where(OrderModel.id == order_id, visible(scope)))
        return OrderView.of(order_to_domain(model)) if model is not None else None

    async def list(self, scope: Scope, page: OffsetPageRequest) -> list[OrderView]:
        # Served by ix_orders_customer_id_id: WHERE customer_id = ? ORDER BY id DESC.
        statement = (
            select(OrderModel)
            .where(visible(scope))
            .order_by(OrderModel.id.desc())
            .offset(page.offset)
            .limit(page.limit)
        )
        return [OrderView.of(order_to_domain(model)) for model in await self._session.scalars(statement)]

    async def count(self, scope: Scope) -> int:
        return await self._session.scalar(select(func.count()).select_from(OrderModel).where(visible(scope))) or 0


class SqlProductQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, page: OffsetPageRequest) -> list[ProductView]:
        statement = select(ProductModel).order_by(ProductModel.id).offset(page.offset).limit(page.limit)
        return [ProductView.of(product_to_domain(model)) for model in await self._session.scalars(statement)]

    async def count(self) -> int:
        return await self._session.scalar(select(func.count()).select_from(ProductModel)) or 0


class SqlCustomerQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, customer_id: uuid.UUID) -> CustomerView | None:
        row = (
            await self._session.execute(
                select(CustomerModel.id, CustomerModel.name).where(CustomerModel.id == customer_id)
            )
        ).one_or_none()
        return CustomerView(id=row.id, name=row.name) if row is not None else None

    async def list(self, page: OffsetPageRequest) -> list[CustomerView]:
        statement = (
            select(CustomerModel.id, CustomerModel.name)
            .order_by(CustomerModel.id)
            .offset(page.offset)
            .limit(page.limit)
        )
        return [CustomerView(id=row.id, name=row.name) for row in await self._session.execute(statement)]

    async def count(self) -> int:
        return await self._session.scalar(select(func.count()).select_from(CustomerModel)) or 0


class SqlAccountQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_for_customer(self, customer_id: uuid.UUID) -> AccountView | None:
        balance = await self._session.scalar(
            select(AccountModel.balance).where(AccountModel.customer_id == customer_id)
        )
        return AccountView(balance=balance) if balance is not None else None


class SqlLedgerQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, customer_id: uuid.UUID, page: OffsetPageRequest) -> list[LedgerEntryView]:
        # The account by uq_accounts_customer_id, its entries by ix_ledger_entries_account_id_id: WHERE account_id = ?
        # ORDER BY id DESC. Entry ids are taken under the account lock, so id order is the order of balance_after.
        statement = (
            select(LedgerEntryModel)
            .join(AccountModel, AccountModel.id == LedgerEntryModel.account_id)
            .where(AccountModel.customer_id == customer_id)
            .order_by(LedgerEntryModel.id.desc())
            .offset(page.offset)
            .limit(page.limit)
        )
        return [LedgerEntryView.of(ledger_entry_to_domain(model)) for model in await self._session.scalars(statement)]

    async def count(self, customer_id: uuid.UUID) -> int:
        statement = (
            select(func.count())
            .select_from(LedgerEntryModel)
            .join(AccountModel, AccountModel.id == LedgerEntryModel.account_id)
            .where(AccountModel.customer_id == customer_id)
        )
        return await self._session.scalar(statement) or 0


class SqlTopUpQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, top_up_id: uuid.UUID, customer_id: uuid.UUID) -> TopUpView | None:
        # The owner is part of the WHERE: someone else's top-up reads as missing.
        model = await self._session.scalar(
            select(TopUpModel).where(TopUpModel.id == top_up_id, TopUpModel.customer_id == customer_id)
        )
        return TopUpView.of(top_up_to_domain(model)) if model is not None else None

    async def list(self, customer_id: uuid.UUID, page: OffsetPageRequest) -> list[TopUpView]:
        # Served by ix_top_ups_customer_id_id: WHERE customer_id = ? ORDER BY id DESC.
        statement = (
            select(TopUpModel)
            .where(TopUpModel.customer_id == customer_id)
            .order_by(TopUpModel.id.desc())
            .offset(page.offset)
            .limit(page.limit)
        )
        return [TopUpView.of(top_up_to_domain(model)) for model in await self._session.scalars(statement)]

    async def count(self, customer_id: uuid.UUID) -> int:
        statement = select(func.count()).select_from(TopUpModel).where(TopUpModel.customer_id == customer_id)
        return await self._session.scalar(statement) or 0


class SqlReconciliationQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_runs(self, page: OffsetPageRequest) -> list[ReconciliationRunView]:
        # Served by ix_reconciliation_runs_started_at_id, read backwards.
        statement = (
            select(ReconciliationRunModel)
            .order_by(ReconciliationRunModel.started_at.desc(), ReconciliationRunModel.id.desc())
            .offset(page.offset)
            .limit(page.limit)
        )
        return [
            ReconciliationRunView.of(reconciliation_run_to_domain(model))
            for model in await self._session.scalars(statement)
        ]

    async def count_runs(self) -> int:
        return await self._session.scalar(select(func.count()).select_from(ReconciliationRunModel)) or 0

    async def get_run(self, run_id: uuid.UUID) -> ReconciliationRunView | None:
        model = await self._session.scalar(select(ReconciliationRunModel).where(ReconciliationRunModel.id == run_id))
        return ReconciliationRunView.of(reconciliation_run_to_domain(model)) if model is not None else None

    async def list_items(
        self, run_id: uuid.UUID, action: ReconciliationAction | None, page: OffsetPageRequest
    ) -> list[ReconciliationItemView]:
        # Served by ix_reconciliation_items_run_id_id; the action is a residual filter over one run's items.
        statement = (
            select(ReconciliationItemModel)
            .where(ReconciliationItemModel.run_id == run_id, _of_action(action))
            .order_by(ReconciliationItemModel.id)
            .offset(page.offset)
            .limit(page.limit)
        )
        return [reconciliation_item_view(model) for model in await self._session.scalars(statement)]

    async def count_items(self, run_id: uuid.UUID, action: ReconciliationAction | None) -> int:
        statement = (
            select(func.count())
            .select_from(ReconciliationItemModel)
            .where(ReconciliationItemModel.run_id == run_id, _of_action(action))
        )
        return await self._session.scalar(statement) or 0


def _of_action(action: ReconciliationAction | None) -> ColumnElement[bool]:
    return ReconciliationItemModel.action == action if action is not None else true()
