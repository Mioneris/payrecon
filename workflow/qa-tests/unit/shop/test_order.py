"""Order of the shop domain (R3, R4, R11): placed from a catalog product, unpaid, at the product's price.

S1: written before `shop.domain.order` exists, so this file is not in the red record (a missing module is a
collection error, not a red); `make mutate` over `shop/domain/*.py` proves it can fail.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from kit.errors import ConflictError
from shop.domain.money import Money
from shop.domain.order import Order, OrderStatus
from shop.domain.product import Product

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(hours=1)


def _product(price: str) -> Product:
    return Product(id=uuid.uuid4(), sku="HEADPHONES-80", title="Наушники", price=Money(Decimal(price)))


def test_c1_status_set_is_unpaid_and_paid():
    """R4: the set of statuses frozen in the revision."""
    assert {status.value for status in OrderStatus} == {"unpaid", "paid"}
    assert OrderStatus.UNPAID == "unpaid"
    assert OrderStatus.PAID == "paid"


@pytest.mark.parametrize("price", ["0.01", "15.00", "80.00", "120.50", "9999999999999999.99"])
def test_c2_place_takes_everything_from_its_arguments(price):
    """R3, R4: amount is the product's price; unpaid, not paid, created now, owned by the customer given."""
    order_id, customer_id = uuid.uuid4(), uuid.uuid4()
    product = _product(price)

    order = Order.place(order_id=order_id, customer_id=customer_id, product=product, now=NOW)

    assert order.id == order_id
    assert order.customer_id == customer_id
    assert order.product_id == product.id
    assert order.amount == Money(Decimal(price))
    assert order.status is OrderStatus.UNPAID
    assert order.paid_at is None
    assert order.created_at == NOW


# ---------------------------------------------------------------- paying (R10 of scratchpad-ledger-order-payment;
# S1: Order exists, so these are red in their bodies — no `pay` yet)


def _placed() -> Order:
    return Order.place(order_id=uuid.uuid4(), customer_id=uuid.uuid4(), product=_product("80.00"), now=NOW)


def test_c3_pay_turns_unpaid_into_paid_at_the_moment_given():
    """R10: unpaid -> paid, paid_at is the caller's now; what was placed stays as placed."""
    order = _placed()
    placed = (order.id, order.customer_id, order.product_id, order.amount, order.created_at)

    order.pay(LATER)

    assert order.status is OrderStatus.PAID
    assert order.paid_at == LATER
    assert (order.id, order.customer_id, order.product_id, order.amount, order.created_at) == placed


def test_c4_paying_a_paid_order_is_refused_and_keeps_the_first_payment():
    """R10: paid -> pay is a conflict (order_already_paid); the order keeps its first paid_at."""
    order = _placed()
    order.pay(LATER)

    with pytest.raises(ConflictError) as refused:
        order.pay(LATER + timedelta(minutes=5))

    assert refused.value.code == "order_already_paid"
    assert order.status is OrderStatus.PAID
    assert order.paid_at == LATER
