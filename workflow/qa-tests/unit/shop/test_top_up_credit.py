"""The refusal of a credit whose run does not match its channel says which channel was asked (R19 of
scratchpad-reconciliation.md § Design «Домен»; S3: the mutation run of `TopUp.succeed` found `extra` unasserted —
test_reconciliation_wiring c4 checks the code and that nothing moved, not what the error carries).

`extra` goes to the log and to the 422 of an edge that would surface it: a refusal without the channel would leave a
defect of the caller without its clue.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from shop.domain.errors import TopUpCreditInvalidError
from shop.domain.money import Money
from shop.domain.top_up import CreditedVia, TopUp

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=1)
PAYMENT = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000f1")
RUN = uuid.UUID("0193f1d2-7c00-7000-8000-0000000000e1")


def _pending() -> TopUp:
    top_up = TopUp.create(
        id=uuid.uuid4(), customer_id=uuid.uuid4(), idempotency_key="key-1", amount=Money(Decimal("25.50")), now=NOW
    )
    assert top_up.mark_pending(payment_id=PAYMENT, now=NOW) is True
    return top_up


@pytest.mark.parametrize(
    ("credited_via", "run_id", "channel"),
    [
        pytest.param(CreditedVia.RECONCILIATION, None, "reconciliation", id="recovered_without_its_run"),
        pytest.param(CreditedVia.WEBHOOK, RUN, "webhook", id="webhook_naming_a_run"),
    ],
)
def test_c1_refused_credit_names_the_channel_it_was_asked_for(credited_via, run_id, channel):
    with pytest.raises(TopUpCreditInvalidError) as refused:
        _pending().succeed(credited_via=credited_via, payment_id=PAYMENT, now=LATER, run_id=run_id)

    assert refused.value.extra == {"credited_via": channel}
