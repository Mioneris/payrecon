"""Declarative base of the ``paymock`` schema. Every ORM model of the service inherits it."""

from typing import Final

from sqlalchemy.orm import DeclarativeBase

from kit.db.base import TYPE_ANNOTATION_MAP, service_metadata

SCHEMA: Final = "paymock"


class Base(DeclarativeBase):
    metadata = service_metadata(SCHEMA)
    type_annotation_map = TYPE_ANNOTATION_MAP
