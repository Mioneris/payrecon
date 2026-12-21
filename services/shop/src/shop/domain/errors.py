"""Errors of the shop domain: each refines a kit category, so the HTTP layer maps it without knowing the domain."""

from kit.errors import NotFoundError, ValidationFailedError


class AmountInvalidError(ValidationFailedError):
    code = "amount_invalid"
    default_message = "Сумма должна быть неотрицательной, с точностью до цента и не больше допустимой"


class PriceInvalidError(ValidationFailedError):
    code = "price_invalid"
    default_message = "Цена товара должна быть больше нуля"


class CustomerNotFoundError(NotFoundError):
    code = "customer_not_found"
    default_message = "Покупатель не найден"


class ProductNotFoundError(NotFoundError):
    code = "product_not_found"
    default_message = "Товар не найден"


class OrderNotFoundError(NotFoundError):
    """No such order, or it belongs to someone else: from outside the two look the same."""

    code = "order_not_found"
    default_message = "Заказ не найден"
