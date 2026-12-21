"""The published OpenAPI of the panel's rule body declares the bounds the API enforces (scratchpad-paymock-webhooks
§ Design «HTTP (s6)»: `delay_s` 1..3600, `remaining` 1..1000, each nullable; S3 code pass, found by `make fuzz`).

SPA 5.3 generates its types from this document and the fuzzer generates its requests from it: a bound the document
does not state reads as an unbounded integer. Pydantic writes raw `ge`/`le` (not JSON Schema) when the bounds of a
nullable integer sit on the field instead of inside its type (packages/kit/src/kit/http/schemas.py).
"""

from __future__ import annotations

from typing import Any

import pytest
from qa.kit import assertions as a
from qa.support import paymock

OPENAPI = "/api/paymock/openapi.json"


def _rule_body_schema(request: pytest.FixtureRequest, cleanup: Any) -> dict[str, Any]:
    document = a.status(paymock.client(request, cleanup).get(OPENAPI), 200)
    return document["components"]["schemas"]["FaultRuleIn"]


@pytest.mark.parametrize(
    ("field", "upper"),
    [pytest.param("delay_s", 3600, id="delay_s"), pytest.param("remaining", 1000, id="remaining")],
)
def test_c1_nullable_bounded_field_declares_its_bounds(request, cleanup, field, upper):
    schema = _rule_body_schema(request, cleanup)["properties"][field]

    branches = schema.get("anyOf", [schema])
    integers = [branch for branch in branches if branch.get("type") == "integer"]
    assert len(integers) == 1, f"{field}: one integer branch expected: {schema!r}"
    assert {"type": "null"} in branches, f"{field}: null is allowed by the API: {schema!r}"
    [integer] = integers
    assert (integer.get("minimum"), integer.get("maximum")) == (1, upper), f"{field}: bounds not declared: {schema!r}"
    assert not {"ge", "le"} & set(integer), f"{field}: non-JSON-Schema keys: {schema!r}"
