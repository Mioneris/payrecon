"""Which orders an actor's scope reaches, as a WHERE clause — the same for reading and for changing an order."""

from sqlalchemy import ColumnElement, false

from kit.authz import Scope, ScopeKind
from shop.infrastructure.persistence.models import OrderModel


def visible(scope: Scope) -> ColumnElement[bool]:
    """Fail closed: the shop has customers only, so a scope other than the owner's reaches nothing."""
    match scope.kind:
        case ScopeKind.OWNED if scope.owner_id is not None:
            return OrderModel.customer_id == scope.owner_id
        case _:
            return false()
