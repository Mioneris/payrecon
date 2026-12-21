"""Errors of the paymock domain: each refines a kit category, so the HTTP layer maps it without knowing the domain."""

from kit.errors import ConflictError, NotFoundError, RuleViolationError, UnauthenticatedError, ValidationFailedError


class AmountInvalidError(ValidationFailedError):
    code = "amount_invalid"
    default_message = "Сумма должна быть больше нуля, с точностью до цента и не больше допустимой"


class PaymentNotFoundError(NotFoundError):
    """No such payment, someone else's, or a client secret that does not match: from outside all look the same."""

    code = "payment_not_found"
    default_message = "Платёж не найден"


class PaymentStatusConflictError(ConflictError):
    """The action is not available in the current status; ``extra["status"]`` names it."""

    code = "payment_status_conflict"
    default_message = "Действие недоступно в текущем статусе платежа"


class PaymentExpiredError(ConflictError):
    """The deadline has passed while the payment still awaits payment; ``extra["expires_at"]`` names it."""

    code = "payment_expired"
    default_message = "Срок оплаты платежа истёк"


class PaymentNotDueError(RuleViolationError):
    """Expiry asked before the deadline: a timer that fired early."""

    code = "payment_not_due"
    default_message = "Срок оплаты платежа ещё не истёк"


class IdempotencyKeyReusedError(ConflictError):
    """The key already created a payment with other parameters; ``extra["idempotency_key"]`` names it."""

    code = "idempotency_key_reused"
    default_message = "Ключ идемпотентности уже использован с другими параметрами"


class CardNotSupportedError(RuleViolationError):
    """The number is not a test card; ``extra["last4"]`` names its last digits, the full number goes nowhere."""

    code = "card_not_supported"
    default_message = "Карта не поддерживается: используйте тестовую карту"


class ApiKeyMissingError(UnauthenticatedError):
    code = "api_key_missing"
    default_message = "Не передан ключ магазина"


class ApiKeyInvalidError(UnauthenticatedError):
    """A wrong key or another scheme than ``Bearer``."""

    code = "api_key_invalid"
    default_message = "Неверный ключ магазина"


class FaultRuleInvalidError(RuleViolationError):
    """The rule's fields contradict each other or leave the bounds; ``extra["field"]`` names the field."""

    code = "fault_rule_invalid"
    default_message = "Некорректное правило сбоя"


class FaultRuleNotFoundError(NotFoundError):
    """No such rule, or it has been deleted."""

    code = "fault_rule_not_found"
    default_message = "Правило сбоя не найдено"


class FaultRuleExhaustedError(ConflictError):
    """A spent rule was asked to apply again: a defect, an exhausted rule is never chosen."""

    code = "fault_rule_exhausted"
    default_message = "Правило сбоя исчерпано"


class EventNotFoundError(NotFoundError):
    code = "event_not_found"
    default_message = "Событие не найдено"


class DeliveryStatusConflictError(ConflictError):
    """An attempt's outcome for a delivery that is already final; internal, never reaches HTTP."""

    code = "delivery_status_conflict"
    default_message = "Доставка уже завершена"
