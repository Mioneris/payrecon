"""Commands of the shop.

A command that writes is one unit of work. The actor is resolved before the transaction (a bad token costs no
database round trip); everything the write relies on is read inside it, because the unit of work refuses a session
that a read has already put into a transaction. No outbox: an order's facts have no consumer yet (D-0004).
"""

import uuid
from enum import StrEnum

from kit.authz import CurrentPrincipal, Scope
from kit.ids import Clock, IdGenerator
from kit.uow import UnitOfWork
from shop.application.ports import (
    AccessTokens,
    AccountRepository,
    CustomerQueries,
    LedgerRepository,
    OrderRepository,
    ProductRepository,
)
from shop.application.views import LoginView, OrderView
from shop.domain.errors import AccountNotFoundError, CustomerNotFoundError, OrderNotFoundError, ProductNotFoundError
from shop.domain.money import Money
from shop.domain.order import Order, OrderStatus


class PlaceOrder:
    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        products: ProductRepository,
        orders: OrderRepository,
        principal: CurrentPrincipal,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._products = products
        self._orders = orders
        self._principal = principal
        self._ids = ids
        self._clock = clock

    async def __call__(self, product_id: uuid.UUID) -> OrderView:
        actor = await self._principal.get()
        async with self._uow:
            product = await self._products.get(product_id)
            if product is None:
                raise ProductNotFoundError(extra={"product_id": str(product_id)})
            # The amount comes from the catalog, never from the client.
            order = Order.place(
                order_id=self._ids.new_id(),
                customer_id=actor.user_id,
                product=product,
                now=self._clock.now(),
            )
            await self._orders.add(order)
        return OrderView.of(order)


class PayOrder:
    """Pay one's own order from the balance: one debit entry, the balance lowered, the order paid — or nothing at all.

    Idempotent by the order: paying a paid order answers it as it is and writes nothing (I3). The account row is locked
    first and the order second, in every command, so two payments from one balance run one after the other (I1, R7 of
    the spec); a lock not granted within the store's ``lock_timeout`` ends as ``BusyError`` from the unit of work.
    """

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        accounts: AccountRepository,
        orders: OrderRepository,
        ledger: LedgerRepository,
        principal: CurrentPrincipal,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._accounts = accounts
        self._orders = orders
        self._ledger = ledger
        self._principal = principal
        self._ids = ids
        self._clock = clock

    async def __call__(self, order_id: uuid.UUID) -> OrderView:
        actor = await self._principal.get()
        async with self._uow:
            account = await self._accounts.get_for_customer(actor.user_id, for_update=True)
            if account is None:
                raise AccountNotFoundError(extra={"customer_id": str(actor.user_id)})
            # The owner is part of the locking read: someone else's order is neither returned nor waited for.
            order = await self._orders.get(order_id, Scope.owned_by(actor.user_id), for_update=True)
            if order is None:
                raise OrderNotFoundError(extra={"order_id": str(order_id)})
            if order.status is OrderStatus.UNPAID:
                now = self._clock.now()
                # The entry id is taken under the account lock: id order of an account's entries is their order.
                entry = account.debit(order.amount, order_id=order.id, entry_id=self._ids.new_id(), now=now)
                await self._ledger.add(entry)
                await self._accounts.save(account)
                order.pay(now)
                await self._orders.save(order)
        return OrderView.of(order)


class CreditOutcome(StrEnum):
    CREDITED = "credited"
    ALREADY_CREDITED = "already_credited"


class CreditTopUp:
    """Credit a top-up to the customer's balance, once per top-up: a repeat is a no-op that says so.

    No caller yet: receiving top-ups from the payment operator comes later and will call it. The account is locked as
    in ``PayOrder``; the ledger's unique top-up key decides whether the credit is new.
    """

    def __init__(
        self,
        *,
        uow: UnitOfWork,
        accounts: AccountRepository,
        ledger: LedgerRepository,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._accounts = accounts
        self._ledger = ledger
        self._ids = ids
        self._clock = clock

    async def __call__(self, customer_id: uuid.UUID, top_up_id: uuid.UUID, amount: Money) -> CreditOutcome:
        async with self._uow:
            account = await self._accounts.get_for_customer(customer_id, for_update=True)
            if account is None:
                raise AccountNotFoundError(extra={"customer_id": str(customer_id)})
            entry = account.credit(amount, top_up_id=top_up_id, entry_id=self._ids.new_id(), now=self._clock.now())
            if not await self._ledger.add_if_absent(entry):
                # Credited before: the account in memory moved, its row did not — nothing is saved.
                return CreditOutcome.ALREADY_CREDITED
            await self._accounts.save(account)
        return CreditOutcome.CREDITED


class DemoLogin:
    """Demo sign-in: any known customer gets a token in their name, with no secret to prove it (D-0005)."""

    def __init__(self, customers: CustomerQueries, tokens: AccessTokens) -> None:
        self._customers = customers
        self._tokens = tokens

    async def __call__(self, customer_id: uuid.UUID) -> LoginView:
        customer = await self._customers.get(customer_id)
        if customer is None:
            raise CustomerNotFoundError(extra={"customer_id": str(customer_id)})
        return LoginView(token=self._tokens.issue(customer.id), customer=customer)
