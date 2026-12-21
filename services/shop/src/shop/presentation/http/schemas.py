"""Request and response bodies.

Money travels as a decimal string with two places (``"80.00"``): a JSON number is a double. The one body that carries
money in is a top-up's sum, a string of the canon's form (``Amount``); an order's amount comes from the catalog, so
``extra="forbid"`` refuses a client's ``amount`` or ``price`` there.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from kit.pagination import OffsetPage
from shop.application.views import (
    AccountView,
    CustomerView,
    LedgerEntryView,
    LoginView,
    OrderView,
    ProductView,
    ReconciliationItemView,
    ReconciliationRunView,
    TopUpCreatedView,
    TopUpView,
    WebhookOutcome,
)
from shop.domain.ledger import LedgerEntryKind
from shop.domain.order import OrderStatus
from shop.domain.reconciliation import (
    ReconciliationAction,
    ReconciliationFailure,
    ReconciliationStatus,
    ReconciliationTrigger,
)
from shop.domain.top_up import CreditedVia, TopUpStatus

# A non-negative decimal with up to 16 digits before the point and two after: what numeric(18, 2) holds. The domain
# decides the limits (``top_up_amount_out_of_range``), so the client learns the rule, not the pattern.
Amount = Annotated[str, StringConstraints(pattern=r"^(0|[1-9][0-9]{0,15})(\.[0-9]{1,2})?$")]
# Printable ASCII without spaces, as paymock takes it: a key is an identifier the client made, not text.
IDEMPOTENCY_KEY_PATTERN: Final = r"^[\x21-\x7e]{1,255}$"


class DemoLoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID


class CustomerOut(BaseModel):
    id: uuid.UUID
    name: str

    @classmethod
    def of(cls, view: CustomerView) -> Self:
        return cls(id=view.id, name=view.name)


class CustomerPageOut(BaseModel):
    items: list[CustomerOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[CustomerView]) -> Self:
        return cls(
            items=[CustomerOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class AccessTokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - the OAuth token type, not a secret
    expires_in: int
    customer: CustomerOut

    @classmethod
    def of(cls, view: LoginView) -> Self:
        return cls(
            access_token=view.token.access_token,
            expires_in=view.token.expires_in,
            customer=CustomerOut.of(view.customer),
        )


class ProductOut(BaseModel):
    id: uuid.UUID
    sku: str
    title: str
    price: Decimal

    @classmethod
    def of(cls, view: ProductView) -> Self:
        return cls(id=view.id, sku=view.sku, title=view.title, price=view.price)


class ProductPageOut(BaseModel):
    items: list[ProductOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[ProductView]) -> Self:
        return cls(
            items=[ProductOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class PlaceOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID


class OrderOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    amount: Decimal
    status: OrderStatus
    created_at: datetime
    paid_at: datetime | None

    @classmethod
    def of(cls, view: OrderView) -> Self:
        return cls(
            id=view.id,
            product_id=view.product_id,
            amount=view.amount,
            status=view.status,
            created_at=view.created_at,
            paid_at=view.paid_at,
        )


class OrderPageOut(BaseModel):
    items: list[OrderOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[OrderView]) -> Self:
        return cls(
            items=[OrderOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class AccountOut(BaseModel):
    currency: str
    balance: Decimal

    @classmethod
    def of(cls, view: AccountView) -> Self:
        return cls(currency=view.currency, balance=view.balance)


class LedgerEntryOut(BaseModel):
    """``amount`` is signed: a debit is ``"-80.00"``, a credit ``"100.00"``; exactly one reference, by ``kind``."""

    id: uuid.UUID
    kind: LedgerEntryKind
    amount: Decimal
    balance_after: Decimal
    order_id: uuid.UUID | None
    top_up_id: uuid.UUID | None
    created_at: datetime

    @classmethod
    def of(cls, view: LedgerEntryView) -> Self:
        return cls(
            id=view.id,
            kind=view.kind,
            amount=view.amount,
            balance_after=view.balance_after,
            order_id=view.order_id,
            top_up_id=view.top_up_id,
            created_at=view.created_at,
        )


class LedgerEntryPageOut(BaseModel):
    items: list[LedgerEntryOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[LedgerEntryView]) -> Self:
        return cls(
            items=[LedgerEntryOut.of(view) for view in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )


class TopUpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Annotated[Amount, Field(examples=["25.50"])]


class TopUpOut(BaseModel):
    """A top-up as its owner sees it: the shop's status, nothing of the operator's payment."""

    id: uuid.UUID
    amount: Decimal
    currency: str
    status: TopUpStatus
    credited_via: CreditedVia | None
    credited_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, view: TopUpView) -> Self:
        return cls(
            id=view.id,
            amount=view.amount,
            currency=view.currency,
            status=view.status,
            credited_via=view.credited_via,
            credited_at=view.credited_at,
            created_at=view.created_at,
        )


class TopUpCreatedOut(TopUpOut):
    """The answer to creating a top-up: the operator's payment and the secret the browser confirms it with.

    Only here: the secret is not stored and no other answer carries it (D-0031). ``payment_id`` is null when the
    operator refused to make a payment; ``client_secret`` is null then and once the top-up has ended.
    """

    payment_id: uuid.UUID | None
    client_secret: str | None

    @classmethod
    def of_created(cls, view: TopUpCreatedView) -> Self:
        return cls.model_validate(
            {
                **TopUpOut.of(view.top_up).model_dump(),
                "payment_id": view.payment_id,
                "client_secret": view.client_secret,
            }
        )


class TopUpPageOut(BaseModel):
    items: list[TopUpOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[TopUpView]) -> Self:
        return cls(
            items=[TopUpOut.of(view) for view in page.items], total=page.total, limit=page.limit, offset=page.offset
        )


class ReconciliationRunOut(BaseModel):
    """A run of the reconciliation: ``cursor_to`` is set by a succeeded run, ``failure`` by a failed one."""

    id: uuid.UUID
    trigger: ReconciliationTrigger
    status: ReconciliationStatus
    failure: ReconciliationFailure | None
    cursor_from: int
    cursor_to: int | None
    fetched: int
    recovered: int
    started_at: datetime
    finished_at: datetime | None

    @classmethod
    def of(cls, view: ReconciliationRunView) -> Self:
        return cls(
            id=view.id,
            trigger=view.trigger,
            status=view.status,
            failure=view.failure,
            cursor_from=view.cursor_from,
            cursor_to=view.cursor_to,
            fetched=view.fetched,
            recovered=view.recovered,
            started_at=view.started_at,
            finished_at=view.finished_at,
        )


class ReconciliationRunPageOut(BaseModel):
    items: list[ReconciliationRunOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[ReconciliationRunView]) -> Self:
        return cls(
            items=[ReconciliationRunOut.of(view) for view in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )


class ReconciliationItemOut(BaseModel):
    """What a run did with one event; ``top_up_id`` is null for an unknown payment, ``amount`` is the event's sum."""

    id: uuid.UUID
    run_id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    operator_payment_id: uuid.UUID
    top_up_id: uuid.UUID | None
    amount: Decimal
    action: ReconciliationAction
    created_at: datetime

    @classmethod
    def of(cls, view: ReconciliationItemView) -> Self:
        return cls(
            id=view.id,
            run_id=view.run_id,
            event_id=view.event_id,
            event_type=view.event_type,
            operator_payment_id=view.operator_payment_id,
            top_up_id=view.top_up_id,
            amount=view.amount,
            action=view.action,
            created_at=view.created_at,
        )


class ReconciliationItemPageOut(BaseModel):
    items: list[ReconciliationItemOut]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, page: OffsetPage[ReconciliationItemView]) -> Self:
        return cls(
            items=[ReconciliationItemOut.of(view) for view in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )


class WebhookAckOut(BaseModel):
    outcome: WebhookOutcome


_STRING: Final = {"type": "string"}
_UUID: Final = {"type": "string", "format": "uuid"}
_MOMENT: Final = {"type": "string", "format": "date-time"}
OPERATOR_EVENT_SCHEMA: Final[dict[str, Any]] = {
    "title": "EventIn",
    "description": (
        "Событие оператора (paymock `EventOut`) байт в байт, как его подписал оператор. Тело не разбирается схемой: "
        "подпись `Paymock-Signature` проверяется над сырыми байтами до разбора."
    ),
    "type": "object",
    "required": ["id", "type", "seq", "created_at", "data"],
    "properties": {
        "id": _UUID,
        "type": {"type": "string", "examples": ["payment.succeeded", "payment.failed", "payment.expired"]},
        "seq": {"type": "integer"},
        "created_at": _MOMENT,
        "data": {
            "type": "object",
            "required": ["object"],
            "properties": {
                "object": {
                    "type": "object",
                    "required": ["id", "merchant_reference", "amount", "currency", "status"],
                    "properties": {
                        "id": _UUID,
                        "merchant_reference": _STRING,
                        "amount": {"type": "string", "examples": ["25.50"]},
                        "currency": _STRING,
                        "status": _STRING,
                        "card_last4": {"type": ["string", "null"]},
                        "failure_code": {"type": ["string", "null"]},
                        "expires_at": _MOMENT,
                        "created_at": _MOMENT,
                        "updated_at": _MOMENT,
                    },
                }
            },
        },
    },
}
"""The webhook's body for OpenAPI only, inline: nested pydantic models would leave ``#/$defs/…`` references that
``openapi_extra`` does not resolve (fastapi 0.142.2, pydantic 2.13.5)."""
