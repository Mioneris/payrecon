"""Product of the shop domain (N1, beyond the R-list): nothing sells for free, the price is above zero.

S3: the catalog is a seed, so the API never reaches this refusal; it guards `ck_products_price_positive` and, through
`Order.place`, `ck_orders_amount_positive` in the domain before the database.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from kit.errors import ValidationFailedError
from shop.domain.errors import PriceInvalidError
from shop.domain.money import Money
from shop.domain.product import Product


def _product(price: str) -> Product:
    return Product(id=uuid.uuid4(), sku="MUG-15", title="Кружка", price=Money(Decimal(price)))


@pytest.mark.parametrize("price", ["0", "0.00"])
def test_c1_zero_price_is_refused(price):
    with pytest.raises(PriceInvalidError) as refused:
        _product(price)
    assert refused.value.code == "price_invalid"
    assert isinstance(refused.value, ValidationFailedError)
    assert dict(refused.value.extra) == {"price": "0.00"}


@pytest.mark.parametrize("price", ["0.01", "1.00", "15.00", "9999999999999999.99"])
def test_c2_positive_price_is_kept(price):
    product = _product(price)
    assert product.price == Money(Decimal(price))
    assert product.sku == "MUG-15"
    assert product.title == "Кружка"
