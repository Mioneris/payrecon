"""Domain <-> ORM rows. The only place that knows both shapes."""

from shop.domain.money import Money
from shop.domain.order import Order
from shop.domain.product import Product
from shop.infrastructure.persistence.models import OrderModel, ProductModel


def product_to_domain(model: ProductModel) -> Product:
    return Product(id=model.id, sku=model.sku, title=model.title, price=Money(model.price))


def order_to_domain(model: OrderModel) -> Order:
    return Order(
        id=model.id,
        customer_id=model.customer_id,
        product_id=model.product_id,
        amount=Money(model.amount),
        created_at=model.created_at,
        status=model.status,
        paid_at=model.paid_at,
        version=model.version,
    )


def order_to_model(order: Order) -> OrderModel:
    return OrderModel(
        id=order.id,
        customer_id=order.customer_id,
        product_id=order.product_id,
        amount=order.amount.amount,
        status=order.status,
        created_at=order.created_at,
        paid_at=order.paid_at,
        version=order.version,
    )
