"""Authorization primitives used by use cases.

Authentication (who is calling) happens at the edge; authorization (may this actor touch this resource) happens
in the use case after the resource is loaded. Lists are filtered by a mandatory ``Scope`` that defaults to
nothing: a role the service did not map sees an empty list, never everything.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from kit.errors import AppError, ForbiddenError


class AccessLevel(StrEnum):
    """Level of a staff role in one section. ``full`` includes ``view``; a section without a level is "no access"."""

    VIEW = "view"
    FULL = "full"

    def covers(self, required: AccessLevel) -> bool:
        return self is AccessLevel.FULL or required is AccessLevel.VIEW


@dataclass(frozen=True, slots=True)
class Principal:
    """Authenticated actor; a plain user has no access.

    ``access`` maps a section (a ``StrEnum`` value of the service that checks it) to the level the staff role grants
    there. ``super_admin`` is the mark the token carries: the actor lives outside the platform's users — a fact about
    the subject, never a right; read it through ``is_super_admin``.
    """

    user_id: uuid.UUID
    access: Mapping[str, AccessLevel] = field(default_factory=dict[str, AccessLevel])
    super_admin: bool = False

    @property
    def is_super_admin(self) -> bool:
        """The actor has no account to look up."""
        return self.super_admin

    def allows(self, section: str, level: AccessLevel) -> bool:
        granted = self.access.get(section)
        return granted is not None and granted.covers(level)


class CurrentPrincipal(Protocol):
    """Port: the actor of the current unit of work (HTTP request, message, task).

    Resolved lazily so a public operation never fails on a missing token, and each entrypoint supplies its own
    source: the bearer token over HTTP, the system actor in consumers and tasks.
    """

    async def get(self) -> Principal: ...


class Permission[PC](Protocol):
    def is_satisfied_by(self, context: PC) -> bool: ...


def authorize[PC](permission: Permission[PC], context: PC, *, deny: type[AppError] = ForbiddenError) -> None:
    """Raise ``deny`` unless the permission holds.

    Ownership checks pass ``deny=NotFoundError``: someone else's resource must be indistinguishable from a
    missing one, otherwise ids can be probed.
    """
    if not permission.is_satisfied_by(context):
        raise deny


class ScopeKind(StrEnum):
    NOTHING = "nothing"
    OWNED = "owned"
    EVERYTHING = "everything"


@dataclass(frozen=True, slots=True)
class Scope:
    """Visibility of a list for one actor. Query ports require it and translate it to a WHERE clause."""

    kind: ScopeKind
    owner_id: uuid.UUID | None = None

    @classmethod
    def nothing(cls) -> Scope:
        return cls(ScopeKind.NOTHING)

    @classmethod
    def owned_by(cls, owner_id: uuid.UUID) -> Scope:
        return cls(ScopeKind.OWNED, owner_id)

    @classmethod
    def everything(cls) -> Scope:
        return cls(ScopeKind.EVERYTHING)
