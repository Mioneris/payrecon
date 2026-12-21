"""Error hierarchy shared by every layer.

Pure Python on purpose: the domain raises these errors, so the module must not know about HTTP.
Each concrete error declares a stable machine ``code`` (the API contract) and a Russian ``default_message``
(text for people; clients localize by ``code``). The HTTP status is assigned by category in ``kit.http.errors``,
looked up along the exception MRO, so a new subclass is never left without a mapping.
"""

from collections.abc import Mapping
from typing import ClassVar


class AppError(Exception):
    """Base of every expected error. Unexpected exceptions are not subclasses and end up as 500."""

    code: ClassVar[str] = "error"
    default_message: ClassVar[str] = "Ошибка обработки запроса"

    def __init__(self, message: str | None = None, *, extra: Mapping[str, object] | None = None) -> None:
        self.message = message or self.default_message
        self.extra: Mapping[str, object] = extra or {}
        super().__init__(self.message)


class NotFoundError(AppError):
    """The resource does not exist or is not visible to the actor (both look the same from outside)."""

    code = "not_found"
    default_message = "Объект не найден"


class ConflictError(AppError):
    """The request collides with current state: a unique value is taken or the state changed concurrently."""

    code = "conflict"
    default_message = "Конфликт с текущим состоянием"


class RuleViolationError(AppError):
    """The request is well-formed, but a business rule forbids it in the current state."""

    code = "rule_violation"
    default_message = "Действие запрещено правилами"


class ValidationFailedError(AppError):
    """Input is malformed. Raised by the presentation layer; ``extra["errors"]`` lists every problem."""

    code = "validation_failed"
    default_message = "Некорректные данные запроса"


class UnauthenticatedError(AppError):
    """No credentials, broken credentials, or the account is revoked."""

    code = "unauthenticated"
    default_message = "Требуется авторизация"


class ForbiddenError(AppError):
    """The actor is known but the role does not allow the action."""

    code = "forbidden"
    default_message = "Недостаточно прав"


class TooManyRequestsError(AppError):
    """The actor asks too often; the same request is taken after ``retry_after_s`` seconds (also in ``extra``)."""

    code = "too_many_requests"
    default_message = "Слишком много запросов, повторите позже"

    def __init__(
        self, message: str | None = None, *, retry_after_s: int, extra: Mapping[str, object] | None = None
    ) -> None:
        super().__init__(message, extra={**(extra or {}), "retry_after_s": retry_after_s})
        self.retry_after_s = retry_after_s


class UnavailableError(AppError):
    """Nothing is wrong with the request, but it cannot be served right now; the same request may succeed later."""

    code = "unavailable"
    default_message = "Сервис временно недоступен, повторите запрос"
    # Seconds the client waits before repeating the same request.
    retry_after_s: ClassVar[int] = 1


class BusyError(UnavailableError):
    """Another transaction holds the rows this one needs: past the store's lock limit, or in a deadlock the store broke.

    Nothing was saved; the same request may succeed once the other transaction ends.
    """

    code = "busy"
    default_message = "Объект занят другим запросом, повторите"
