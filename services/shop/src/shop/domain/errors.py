"""Errors of the shop domain: each refines a kit category, so the HTTP layer maps it without knowing the domain."""

from kit.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    RuleViolationError,
    UnauthenticatedError,
    UnavailableError,
    ValidationFailedError,
)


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


class TopUpNotFoundError(NotFoundError):
    """No such top-up, or it belongs to someone else: from outside the two look the same."""

    code = "top_up_not_found"
    default_message = "Пополнение не найдено"


class TopUpAmountOutOfRangeError(RuleViolationError):
    """The sum is outside the limits of one top-up; ``extra`` names the sum and both limits (D-0032)."""

    code = "top_up_amount_out_of_range"
    default_message = "Сумма пополнения вне допустимых пределов"


class TopUpCreditInvalidError(ValidationFailedError):
    """A credit whose run does not match its channel: a recovered credit names its run, a webhook's names none.

    A defect of the caller, refused before the top-up moves.
    """

    code = "top_up_credit_invalid"
    default_message = "Зачисление сверкой должно ссылаться на запуск сверки, зачисление вебхуком — нет"


class IdempotencyKeyReusedError(ConflictError):
    """The key already made a top-up of another sum; ``extra["idempotency_key"]`` names it."""

    code = "idempotency_key_reused"
    default_message = "Ключ идемпотентности уже использован с другими параметрами"


class OperatorUnavailableError(UnavailableError):
    """The payment operator did not answer, or answered that it cannot now: the same request may succeed later.

    The top-up stays as it was; a repeat with the same ``Idempotency-Key`` is safe, because the operator's key is the
    top-up's id.
    """

    code = "operator_unavailable"
    default_message = "Платёжный оператор временно недоступен, повторите запрос"


class WebhookSignatureInvalidError(AppError):
    """The webhook carries no signature that proves it came from the operator: missing, malformed, stale or wrong.

    The base category on purpose (400, not 401): there is no authentication scheme to name in ``WWW-Authenticate``
    (RFC 9110 § 15.5.2). Which of the four it was goes to the log only, never to the caller.
    """

    code = "webhook_signature_invalid"
    default_message = "Подпись вебхука недействительна"


class ReconciliationInProgressError(ConflictError):
    """Another run of the reconciliation is live; ``extra["run_id"]`` names it."""

    code = "reconciliation_in_progress"
    default_message = "Сверка уже выполняется"


class ReconciliationRunNotFoundError(NotFoundError):
    code = "reconciliation_run_not_found"
    default_message = "Запуск сверки не найден"


class PanelKeyMissingError(UnauthenticatedError):
    code = "api_key_missing"
    default_message = "Не передан ключ панели магазина"


class PanelKeyInvalidError(UnauthenticatedError):
    """A wrong key, another scheme than ``Bearer`` or a customer's token: the panel takes its key only."""

    code = "api_key_invalid"
    default_message = "Неверный ключ панели магазина"
