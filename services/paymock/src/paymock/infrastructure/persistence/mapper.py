"""Domain <-> ORM rows. The only place that knows both shapes."""

from paymock.application.views import EventView, PaymentView
from paymock.domain.events import PaymentEvent
from paymock.domain.money import CURRENCY, Money
from paymock.domain.payment import Payment
from paymock.infrastructure.persistence.models import EventModel, PaymentModel


def payment_row(payment: Payment) -> dict[str, object]:
    """Column values of a new payment: what it was created with and its first state."""
    return {
        "id": payment.id,
        "merchant_id": payment.merchant_id,
        "merchant_reference": payment.merchant_reference,
        "idempotency_key": payment.idempotency_key,
        "client_secret": payment.client_secret,
        "amount": payment.amount.amount,
        "currency": CURRENCY,
        "expires_at": payment.expires_at,
        "created_at": payment.created_at,
        **_moving_columns(payment),
    }


def _moving_columns(payment: Payment) -> dict[str, object]:
    # Everything that changes over a payment's life — one place for it, for the insert and the update alike.
    return {
        "status": payment.status,
        "card_last4": payment.card_last4,
        "failure_code": payment.failure_code,
        "updated_at": payment.updated_at,
        "version": payment.version,
    }


def update_payment_model(payment: Payment, model: PaymentModel) -> None:
    for column, value in _moving_columns(payment).items():
        setattr(model, column, value)


def payment_to_domain(model: PaymentModel) -> Payment:
    return Payment(
        id=model.id,
        merchant_id=model.merchant_id,
        merchant_reference=model.merchant_reference,
        idempotency_key=model.idempotency_key,
        client_secret=model.client_secret,
        amount=Money(model.amount),
        status=model.status,
        card_last4=model.card_last4,
        failure_code=model.failure_code,
        expires_at=model.expires_at,
        created_at=model.created_at,
        updated_at=model.updated_at,
        version=model.version,
    )


def event_row(event: PaymentEvent) -> dict[str, object]:
    """Column values of an event, its position (``seq``) aside: the feed assigns it under its lock."""
    return {"id": event.event_id, "payment_id": event.payment_id, "type": event.type, "created_at": event.occurred_at}


def event_to_view(event: EventModel, payment: PaymentModel) -> EventView:
    return EventView(
        id=event.id,
        type=event.type,
        seq=event.seq,
        created_at=event.created_at,
        payment=PaymentView.of(payment_to_domain(payment)),
    )
