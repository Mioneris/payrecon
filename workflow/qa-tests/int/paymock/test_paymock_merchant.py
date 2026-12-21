"""The merchant's key and the merchant's scope beyond M4 (S3, pass over the code; scratchpad-paymock-payments § Design,
HTTP and Application).

- Another scheme carrying the right key is refused: § Design — "Чужая схема или неверный ключ → 401 api_key_invalid".
  M4 sends `Basic` with a wrong key, so the scheme check alone was never what refused it.
- A payment of another merchant reads as missing (`GetPayment`: the merchant is in the WHERE). The stand has one
  merchant (B14), so the other one's payment is written straight to the stand database under a random merchant id;
  it carries no events, so deleting it at the end shifts nothing in the feed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from qa.kit import assertions as a
from qa.support import paymock

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
# expires_at ahead of the wall clock: a payment past it is expired by paymock's background reconciliation (3.2),
# which writes an event and a delivery, and the row could no longer be deleted (FK RESTRICT).

INSERT_PAYMENT = (
    "INSERT INTO paymock.payments (id, merchant_id, merchant_reference, idempotency_key, client_secret, amount,"
    " currency, status, card_last4, failure_code, expires_at, created_at, updated_at)"
    " VALUES (%s, %s, %s, %s, %s, '12.50', 'USD', 'requires_payment', NULL, NULL, %s, %s, %s)"
)


@pytest.mark.parametrize("scheme", ["Basic", "Token"])
@pytest.mark.parametrize(
    "entry",
    [pytest.param("create", id="create"), pytest.param("get", id="get_payment"), pytest.param("events", id="events")],
)
def test_c1_another_scheme_with_the_right_key_is_api_key_invalid(request, cleanup, case, stand_db, scheme, entry):  # noqa: PLR0913, PLR0917
    payment = paymock.new_payment(paymock.merchant(request, cleanup), case)
    api = paymock.client(request, cleanup).with_headers(Authorization=f"{scheme} {paymock.api_key()}")
    reference = paymock.unique(case, "merchant_reference")

    if entry == "create":
        response = api.post(
            paymock.PAYMENTS,
            json=paymock.payment_body(reference),
            headers={"Idempotency-Key": paymock.unique(case, "idempotency_key")},
        )
    elif entry == "get":
        response = api.get(paymock.payment_path(payment["id"]))
    else:
        response = api.get(paymock.EVENTS)
    body = a.error(response, "unauthorized", code="api_key_invalid")

    assert response.headers.get("WWW-Authenticate", "").startswith("Bearer"), dict(response.headers)
    assert "items" not in body
    assert payment["client_secret"] not in response.text
    assert stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (reference,)) == []


def test_c2_another_merchants_payment_is_payment_not_found(request, cleanup, stand_db):
    other_merchant, payment_id = uuid.uuid4(), uuid.uuid4()
    stand_db.execute(
        INSERT_PAYMENT,
        (
            payment_id,
            other_merchant,
            f"QA-{uuid.uuid4().hex[:12]}",
            f"QA-{uuid.uuid4().hex}",
            "qa-other-merchants-secret",
            datetime.now(UTC) + timedelta(minutes=30),
            NOW,
            NOW,
        ),
    )
    cleanup.add(
        f"payment {payment_id}", lambda: stand_db.execute("DELETE FROM paymock.payments WHERE id = %s", (payment_id,))
    )

    response = paymock.merchant(request, cleanup).get(paymock.payment_path(payment_id))
    body = a.error(response, "not_found", code="payment_not_found")

    assert a.field(body, "extra.payment_id") == str(payment_id)
    assert "qa-other-merchants-secret" not in response.text
