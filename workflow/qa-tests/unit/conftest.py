"""In-process layer: real database, mocks only for `mockable` from the contract.

ASGI projects: define a session-scoped engine on the qa database and a transactional
`session` fixture here; never mock repositories or the unit of work.
"""

from __future__ import annotations

