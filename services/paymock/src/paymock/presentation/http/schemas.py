"""Request and response bodies.

Money travels as a decimal string with two places at most (``"12.50"``): a JSON number is a double. The bodies of
requests are strict (``extra="forbid"``): a field the API does not know is refused, not ignored.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field

from kit.http.schemas import JSON_INTEGER, JsonInt
from kit.pagination import OffsetPage
from paymock.application.views import DeliveryView, EventView, FaultRuleView, PaymentView
from paymock.domain.card import FailureCode
from paymock.domain.deliveries import DeliveryFailure, DeliveryStatus, DeliveryTrigger
from paymock.domain.events import EventType
from paymock.domain.faults import MAX_DELAY_S, MAX_REMAINING, FaultMode
from paymock.domain.money import CURRENCY
from paymock.domain.payment import PaymentStatus

# A positive or zero decimal with up to 16 digits before the point and two after: what numeric(18, 2) holds. Zero
# passes the schema and is refused by the domain (amount_invalid), so the client learns the rule, not the pattern.
AMOUNT_PATTERN = r"^(0|[1-9][0-9]{0,15})(\.[0-9]{1,2})?$"
# Printable ASCII without spaces: a key or a reference is an identifier the merchant made, not text.
IDEMPOTENCY_KEY_PATTERN = r"^[\x21-\x7e]{1,255}$"
MERCHANT_REFERENCE_PATTERN = r"^[\x21-\x7e]{1,64}$"


class CreatePaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Annotated[str, Field(pattern=AMOUNT_PATTERN, examples=["12.50"])]
    currency: Literal["USD"]
    merchant_reference: Annotated[str, Field(pattern=MERCHANT_REFERENCE_PATTERN)]


class CardIn(BaseModel):
    """A test card. Only ``number`` decides anything; the rest is checked for form, as a real form would be."""

    model_config = ConfigDict(extra="forbid")

    number: Annotated[str, Field(pattern=r"^[0-9]{12,19}$")]
    exp_month: JsonInt = Field(ge=1, le=12)
    exp_year: JsonInt = Field(ge=2000, le=2100)
    cvc: Annotated[str, Field(pattern=r"^[0-9]{3,4}$")]


class ConfirmPaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_secret: Annotated[str, Field(min_length=1, max_length=128)]
    card: CardIn


class PaymentObjectOut(BaseModel):
    """The payment as an event carries it: everything the merchant sees but the client secret."""

    id: uuid.UUID
    merchant_reference: str
    amount: Decimal
    currency: str
    status: PaymentStatus
    card_last4: str | None
    failure_code: FailureCode | None
    expires_at: datetime
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, view: PaymentView) -> Self:
        return cls(
            id=view.id,
            merchant_reference=view.merchant_reference,
            amount=view.amount,
            currency=view.currency,
            status=view.status,
            card_last4=view.card_last4,
            failure_code=view.failure_code,
            expires_at=view.expires_at,
            created_at=view.created_at,
            updated_at=view.updated_at,
        )


class PaymentOut(PaymentObjectOut):
    """The merchant's payment with the secret it hands to the browser."""

    client_secret: str

    @classmethod
    def of(cls, view: PaymentView) -> Self:
        return cls.model_validate({**PaymentObjectOut.of(view).model_dump(), "client_secret": view.client_secret})


class PublicPaymentOut(BaseModel):
    """What the browser learns of the payment it pays: no reference, no secret, no merchant's moments."""

    id: uuid.UUID
    status: PaymentStatus
    amount: Decimal
    currency: str = CURRENCY
    card_last4: str | None
    failure_code: FailureCode | None
    expires_at: datetime

    @classmethod
    def of(cls, view: PaymentView) -> Self:
        return cls(
            id=view.id,
            status=view.status,
            amount=view.amount,
            currency=view.currency,
            card_last4=view.card_last4,
            failure_code=view.failure_code,
            expires_at=view.expires_at,
        )


class EventDataOut(BaseModel):
    object: PaymentObjectOut


class EventOut(BaseModel):
    """One fact of the feed; ``seq`` is its position, ``data.object`` the payment after it."""

    id: uuid.UUID
    type: EventType
    seq: int
    created_at: datetime
    data: EventDataOut

    @classmethod
    def of(cls, view: EventView) -> Self:
        return cls(
            id=view.id,
            type=view.type,
            seq=view.seq,
            created_at=view.created_at,
            data=EventDataOut(object=PaymentObjectOut.of(view.payment)),
        )


class EventPageOut(BaseModel):
    items: list[EventOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[EventView]) -> Self:
        return cls(
            items=[EventOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class FaultRuleIn(BaseModel):
    """A rule of the panel.

    Bounds are the schema's; which mode takes ``delay_s`` is the domain's rule (``fault_rule_invalid``), so the
    client learns the rule, not a schema error.
    """

    model_config = ConfigDict(extra="forbid")

    mode: FaultMode
    # Bounds inside the nullable type, ahead of the check (kit/http/schemas.py): on the field pydantic writes raw
    # ge/le into OpenAPI, and clients see an unbounded integer.
    delay_s: Annotated[int, Field(ge=1, le=MAX_DELAY_S), JSON_INTEGER] | None = None
    remaining: Annotated[int, Field(ge=1, le=MAX_REMAINING), JSON_INTEGER] | None = None
    event_type: EventType | None = None
    payment_id: uuid.UUID | None = None


class FaultRuleOut(BaseModel):
    """``remaining`` null — unlimited; 0 — spent, kept for history."""

    id: uuid.UUID
    mode: FaultMode
    delay_s: int | None
    remaining: int | None
    event_type: EventType | None
    payment_id: uuid.UUID | None
    created_at: datetime

    @classmethod
    def of(cls, view: FaultRuleView) -> Self:
        return cls(
            id=view.id,
            mode=view.mode,
            delay_s=view.delay_s,
            remaining=view.remaining,
            event_type=view.event_type,
            payment_id=view.payment_id,
            created_at=view.created_at,
        )


class FaultRulePageOut(BaseModel):
    items: list[FaultRuleOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[FaultRuleView]) -> Self:
        return cls(
            items=[FaultRuleOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class DeliveryOut(BaseModel):
    """One delivery of one event.

    ``attempt`` — attempts made of ``max_attempts``; ``response_code`` and ``last_failure`` describe the last one;
    ``next_attempt_at`` is set while it is ``scheduled``.
    """

    id: uuid.UUID
    event_id: uuid.UUID
    event_type: EventType
    payment_id: uuid.UUID
    trigger: DeliveryTrigger
    status: DeliveryStatus
    attempt: int
    max_attempts: int
    response_code: int | None
    last_failure: DeliveryFailure | None
    fault: FaultMode | None
    next_attempt_at: datetime | None
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, view: DeliveryView, *, max_attempts: int) -> Self:
        return cls(
            id=view.id,
            event_id=view.event_id,
            event_type=view.event_type,
            payment_id=view.payment_id,
            trigger=view.trigger,
            status=view.status,
            attempt=view.attempt,
            max_attempts=max_attempts,
            response_code=view.response_code,
            last_failure=view.last_failure,
            fault=view.fault,
            next_attempt_at=view.next_attempt_at,
            delivered_at=view.delivered_at,
            created_at=view.created_at,
            updated_at=view.updated_at,
        )


class DeliveryPageOut(BaseModel):
    items: list[DeliveryOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[DeliveryView], *, max_attempts: int) -> Self:
        return cls(
            items=[DeliveryOut.of(view, max_attempts=max_attempts) for view in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )
