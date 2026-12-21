"""Errors of the shop domain: each refines a kit category, so the HTTP layer maps it without knowing the domain."""

from kit.errors import ConflictError, NotFoundError, RuleViolationError, ValidationFailedError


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


class AccountNotFoundError(NotFoundError):
    """The customer has no account: every seeded customer has one, so only a customer made outside the seed lacks it."""

    code = "account_not_found"
    default_message = "Счёт не найден"


class InsufficientFundsError(RuleViolationError):
    """The balance does not cover the amount; nothing was written."""

    code = "insufficient_funds"
    default_message = "Недостаточно средств на балансе"


class OrderAlreadyPaidError(ConflictError):
    """The order is paid already. Unreachable through the API: paying a paid order again answers it as it is."""

    code = "order_already_paid"
    default_message = "Заказ уже оплачен"


class LedgerEntryInvalidError(ValidationFailedError):
    """An entry without exactly the reference of its kind, or moving no money: a defect of the caller."""

    code = "ledger_entry_invalid"
    default_message = "Проводка должна менять баланс и ссылаться ровно на заказ или пополнение по своему виду"
