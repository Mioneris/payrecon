"""ORM models of the ``shop`` schema.

Every model of the service lives in or is imported into this module, so ``METADATA`` carries every table.
There are no models yet.
"""

from shop.infrastructure.persistence.base import Base

# The service schema with every table registered: what migrations and drift checks compare against.
METADATA = Base.metadata
