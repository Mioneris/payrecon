"""Read side of the shop: views for the client, keyset pages by id.

The catalog and the customers go by id ascending, a customer's orders and ledger entries newest first (UUIDv7 ids are
time-ordered).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kit.authz import Scope
from kit.pagination import CursorPage, PageRequest, page_from_rows
from shop.application.views import AccountView, CustomerView, LedgerEntryView, OrderView, ProductView
from shop.infrastructure.persistence.mapper import ledger_entry_to_domain, order_to_domain, product_to_domain
from shop.infrastructure.persistence.models import (
    AccountModel,
    CustomerModel,
    LedgerEntryModel,
    OrderModel,
    ProductModel,
)
from shop.infrastructure.persistence.visibility import visible


class SqlOrderQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, order_id: uuid.UUID, scope: Scope) -> OrderView | None:
        model = await self._session.scalar(select(OrderModel).where(OrderModel.id == order_id, visible(scope)))
        return OrderView.of(order_to_domain(model)) if model is not None else None

    async def list(self, scope: Scope, page: PageRequest) -> CursorPage[OrderView]:
        # Served by ix_orders_customer_id_id: WHERE customer_id = ? ORDER BY id DESC.
        statement = select(OrderModel).where(visible(scope)).order_by(OrderModel.id.desc()).limit(page.limit + 1)
        if page.after is not None:
            statement = statement.where(OrderModel.id < page.after)
        rows = list(await self._session.scalars(statement))
        model_page = page_from_rows(rows, page, lambda model: model.id)
        return CursorPage(
            items=[OrderView.of(order_to_domain(model)) for model in model_page.items],
            next_cursor=model_page.next_cursor,
        )


class SqlProductQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, page: PageRequest) -> CursorPage[ProductView]:
        statement = select(ProductModel).order_by(ProductModel.id).limit(page.limit + 1)
        if page.after is not None:
            statement = statement.where(ProductModel.id > page.after)
        rows = list(await self._session.scalars(statement))
        model_page = page_from_rows(rows, page, lambda model: model.id)
        return CursorPage(
            items=[ProductView.of(product_to_domain(model)) for model in model_page.items],
            next_cursor=model_page.next_cursor,
        )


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

    async def list(self, page: PageRequest) -> CursorPage[CustomerView]:
        statement = select(CustomerModel.id, CustomerModel.name).order_by(CustomerModel.id).limit(page.limit + 1)
        if page.after is not None:
            statement = statement.where(CustomerModel.id > page.after)
        rows = [CustomerView(id=row.id, name=row.name) for row in await self._session.execute(statement)]
        return page_from_rows(rows, page, lambda view: view.id)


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

    async def list(self, customer_id: uuid.UUID, page: PageRequest) -> CursorPage[LedgerEntryView]:
        # The account by uq_accounts_customer_id, its entries by ix_ledger_entries_account_id_id: WHERE account_id = ?
        # ORDER BY id DESC. Entry ids are taken under the account lock, so id order is the order of balance_after.
        statement = (
            select(LedgerEntryModel)
            .join(AccountModel, AccountModel.id == LedgerEntryModel.account_id)
            .where(AccountModel.customer_id == customer_id)
            .order_by(LedgerEntryModel.id.desc())
            .limit(page.limit + 1)
        )
        if page.after is not None:
            statement = statement.where(LedgerEntryModel.id < page.after)
        rows = list(await self._session.scalars(statement))
        model_page = page_from_rows(rows, page, lambda model: model.id)
        return CursorPage(
            items=[LedgerEntryView.of(ledger_entry_to_domain(model)) for model in model_page.items],
            next_cursor=model_page.next_cursor,
        )
