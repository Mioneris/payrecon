"""Field types of request bodies that must mean the same in every service: they are part of the API contract.

``JsonInt`` is what JSON Schema calls an integer — a number with no fractional part, ``5`` or ``5.0``. Pydantic's lax
``int`` also takes ``true`` as 1 and ``"5"`` as 5, which the schema does not allow (fuzz stored ``false`` as 0 units);
its strict ``int`` refuses ``5.0``, which the schema does allow. Booleans and strings are refused here, everything
else is left to ``int``.

Bounds go on the field — ``units: JsonInt = Field(ge=0)`` — not into a nested ``Annotated[JsonInt, Field(ge=0)]``:
pydantic 2.13 then writes raw ``ge``/``le`` into the OpenAPI schema instead of ``minimum``/``maximum``, and clients
(and the fuzzer) see an unbounded integer. An integer that may be null has the same trouble with bounds on the field;
there they go inside the type, ahead of the check: ``Annotated[int, Field(ge=0), JSON_INTEGER] | None``.
"""

from typing import Annotated

from pydantic import BeforeValidator


def _json_integer(value: object) -> object:
    # bool is a subclass of int in Python, and a string is not a JSON number at all.
    if isinstance(value, bool | str):
        msg = "must be a JSON integer"
        raise ValueError(msg)  # noqa: TRY004 - pydantic turns ValueError into a validation error, TypeError it does not
    return value


JSON_INTEGER = BeforeValidator(_json_integer)
JsonInt = Annotated[int, JSON_INTEGER]
