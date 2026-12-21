"""Order.pay refusal detail (R10 of scratchpad-ledger-order-payment § Design), S3: the refused second payment names
the order in `extra`. `test_order.py` is in the red record of S1 and is not edited, so this lives apart.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from shop.domain.errors import OrderAlreadyPaidError
from shop.domain.money import Money
from shop.domain.order import Order
from shop.domain.product import Product

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def test_c1_second_payment_names_the_order():
    product = Product(id=uuid.uuid4(), sku="MUG-15", title="Кружка", price=Money(Decimal("15.00")))
    order = Order.place(order_id=uuid.uuid4(), customer_id=uuid.uuid4(), product=product, now=NOW)
    order.pay(NOW)

    with pytest.raises(OrderAlreadyPaidError) as refused:
        order.pay(NOW)

    assert refused.value.extra == {"order_id": str(order.id)}
