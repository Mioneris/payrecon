"""Commands of the shop.

A command that writes is one unit of work. The actor is resolved before the transaction (a bad token costs no
database round trip); everything the write relies on is read inside it, because the unit of work refuses a session
that a read has already put into a transaction. No outbox: an order's facts have no consumer yet (D-0004).
"""

import uuid

from kit.authz import CurrentPrincipal
from kit.ids import Clock, IdGenerator
from kit.uow import UnitOfWork
from shop.application.ports import AccessTokens, CustomerQueries, OrderRepository, ProductRepository
from shop.application.views import LoginView, OrderView
from shop.domain.errors import CustomerNotFoundError, ProductNotFoundError
from shop.domain.order import Order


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
