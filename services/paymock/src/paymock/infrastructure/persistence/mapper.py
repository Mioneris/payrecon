"""Domain <-> ORM rows. The only place that knows both shapes."""

from paymock.application.views import EventView, PaymentView
from paymock.domain.deliveries import WebhookDelivery
from paymock.domain.events import PaymentEvent
from paymock.domain.faults import FaultRule
from paymock.domain.money import CURRENCY, Money
from paymock.domain.payment import Payment
from paymock.infrastructure.persistence.models import EventModel, FaultRuleModel, PaymentModel, WebhookDeliveryModel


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


def fault_rule_row(rule: FaultRule) -> dict[str, object]:
    return {
        "id": rule.id,
        "mode": rule.mode,
        "delay_s": rule.delay_s,
        "event_type": rule.event_type,
        "payment_id": rule.payment_id,
        "created_at": rule.created_at,
        **_rule_moving_columns(rule),
    }


def _rule_moving_columns(rule: FaultRule) -> dict[str, object]:
    return {
        "remaining": rule.remaining,
        "updated_at": rule.updated_at,
        "is_deleted": rule.deleted_at is not None,
        "deleted_at": rule.deleted_at,
        "version": rule.version,
    }


def update_fault_rule_model(rule: FaultRule, model: FaultRuleModel) -> None:
    for column, value in _rule_moving_columns(rule).items():
        setattr(model, column, value)


def fault_rule_to_domain(model: FaultRuleModel) -> FaultRule:
    return FaultRule(
        id=model.id,
        mode=model.mode,
        delay_s=model.delay_s,
        remaining=model.remaining,
        event_type=model.event_type,
        payment_id=model.payment_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
        deleted_at=model.deleted_at,
        version=model.version,
    )


def delivery_row(delivery: WebhookDelivery) -> dict[str, object]:
    return {
        "id": delivery.id,
        "event_id": delivery.event_id,
        "trigger": delivery.trigger,
        "fault": delivery.fault,
        "fault_rule_id": delivery.fault_rule_id,
        "created_at": delivery.created_at,
        **_delivery_moving_columns(delivery),
    }


def _delivery_moving_columns(delivery: WebhookDelivery) -> dict[str, object]:
    return {
        "status": delivery.status,
        "attempt": delivery.attempt,
        "response_code": delivery.response_code,
        "last_failure": delivery.last_failure,
        "next_attempt_at": delivery.next_attempt_at,
        "delivered_at": delivery.delivered_at,
        "updated_at": delivery.updated_at,
        "version": delivery.version,
    }


def update_delivery_model(delivery: WebhookDelivery, model: WebhookDeliveryModel) -> None:
    for column, value in _delivery_moving_columns(delivery).items():
        setattr(model, column, value)


def delivery_to_domain(model: WebhookDeliveryModel) -> WebhookDelivery:
    return WebhookDelivery(
        id=model.id,
        event_id=model.event_id,
        trigger=model.trigger,
        fault=model.fault,
        fault_rule_id=model.fault_rule_id,
        status=model.status,
        attempt=model.attempt,
        response_code=model.response_code,
        last_failure=model.last_failure,
        next_attempt_at=model.next_attempt_at,
        delivered_at=model.delivered_at,
        created_at=model.created_at,
        updated_at=model.updated_at,
        version=model.version,
    )
