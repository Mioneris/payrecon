"""Authentication failures. Distinct codes let a client refresh an expired token instead of logging out."""

from kit.errors import UnauthenticatedError


class TokenMissingError(UnauthenticatedError):
    code = "token_missing"
    default_message = "Требуется авторизация"


class TokenInvalidError(UnauthenticatedError):
    code = "token_invalid"
    default_message = "Недействительный токен"


class TokenExpiredError(UnauthenticatedError):
    code = "token_expired"
    default_message = "Срок действия токена истёк"


class UserRevokedError(UnauthenticatedError):
    code = "user_revoked"
    default_message = "Учётная запись заблокирована или удалена"
