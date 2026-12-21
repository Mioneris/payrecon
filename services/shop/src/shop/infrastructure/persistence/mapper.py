"""Domain <-> ORM rows. The only place that knows both shapes."""

from shop.application.ports import ReconciliationItemEntry, WebhookJournalEntry
from shop.application.views import ReconciliationItemView
from shop.domain.account import Account
from shop.domain.ledger import LedgerEntry
from shop.domain.money import Money
from shop.domain.order import Order
from shop.domain.product import Product
from shop.domain.reconciliation import ReconciliationRun
from shop.domain.top_up import TopUp
from shop.infrastructure.persistence.models import (
    AccountModel,
    LedgerEntryModel,
    OrderModel,
    ProductModel,
    ReconciliationItemModel,
    ReconciliationRunModel,
    TopUpModel,
    WebhookEventModel,
)


def product_to_domain(model: ProductModel) -> Product:
    return Product(id=model.id, sku=model.sku, title=model.title, price=Money(model.price))


def order_to_domain(model: OrderModel) -> Order:
    return Order(
        id=model.id,
        customer_id=model.customer_id,
        product_id=model.product_id,
        amount=Money(model.amount),
        created_at=model.created_at,
        status=model.status,
        paid_at=model.paid_at,
        version=model.version,
    )


def order_to_model(order: Order) -> OrderModel:
    # Identity and what the order was placed with here, everything that changes over its life in
    # ``update_order_model`` — one place for it.
    model = OrderModel(
        id=order.id,
        customer_id=order.customer_id,
        product_id=order.product_id,
        amount=order.amount.amount,
        created_at=order.created_at,
    )
    update_order_model(order, model)
    return model


def update_order_model(order: Order, model: OrderModel) -> None:
    model.status = order.status
    model.paid_at = order.paid_at
    model.version = order.version


def account_to_domain(model: AccountModel) -> Account:
    return Account(id=model.id, customer_id=model.customer_id, balance=Money(model.balance))


def update_account_model(account: Account, model: AccountModel) -> None:
    # Only the balance moves: the owner and the currency are fixed when the account is opened.
    model.balance = account.balance.amount


def ledger_entry_row(entry: LedgerEntry) -> dict[str, object]:
    """Column values of an entry: the stored amount is the signed ``delta`` (D-0015)."""
    return {
        "id": entry.id,
        "account_id": entry.account_id,
        "kind": entry.kind,
        "amount": entry.delta,
        "balance_after": entry.balance_after.amount,
        "order_id": entry.order_id,
        "top_up_id": entry.top_up_id,
        "created_at": entry.created_at,
    }


def ledger_entry_to_domain(model: LedgerEntryModel) -> LedgerEntry:
    return LedgerEntry(
        id=model.id,
        account_id=model.account_id,
        kind=model.kind,
        amount=Money(abs(model.amount)),
        balance_after=Money(model.balance_after),
        order_id=model.order_id,
        top_up_id=model.top_up_id,
        created_at=model.created_at,
    )


def top_up_to_domain(model: TopUpModel) -> TopUp:
    return TopUp(
        id=model.id,
        customer_id=model.customer_id,
        idempotency_key=model.idempotency_key,
        amount=Money(model.amount),
        status=model.status,
        operator_payment_id=model.operator_payment_id,
        credited_via=model.credited_via,
        credited_at=model.credited_at,
        recovered_by_run_id=model.recovered_by_run_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def top_up_row(top_up: TopUp) -> dict[str, object]:
    """Column values of a new top-up: ``add_if_absent`` inserts them with ``ON CONFLICT``, not through the session."""
    return {
        "id": top_up.id,
        "customer_id": top_up.customer_id,
        "idempotency_key": top_up.idempotency_key,
        "amount": top_up.amount.amount,
        "status": top_up.status,
        "operator_payment_id": top_up.operator_payment_id,
        "credited_via": top_up.credited_via,
        "credited_at": top_up.credited_at,
        "recovered_by_run_id": top_up.recovered_by_run_id,
        "created_at": top_up.created_at,
        "updated_at": top_up.updated_at,
    }


def update_top_up_model(top_up: TopUp, model: TopUpModel) -> None:
    # The owner, the key and the sum are fixed when the top-up is made; everything else moves with its status.
    model.status = top_up.status
    model.operator_payment_id = top_up.operator_payment_id
    model.credited_via = top_up.credited_via
    model.credited_at = top_up.credited_at
    model.recovered_by_run_id = top_up.recovered_by_run_id
    model.updated_at = top_up.updated_at


def webhook_event_to_model(entry: WebhookJournalEntry) -> WebhookEventModel:
    return WebhookEventModel(
        id=entry.id,
        event_id=entry.event_id,
        payment_id=entry.payment_id,
        type=entry.type,
        signature_ok=entry.signature_ok,
        outcome=entry.outcome,
        received_at=entry.received_at,
    )


def reconciliation_run_to_domain(model: ReconciliationRunModel) -> ReconciliationRun:
    return ReconciliationRun(
        id=model.id,
        trigger=model.trigger,
        status=model.status,
        cursor_from=model.cursor_from,
        cursor_to=model.cursor_to,
        fetched=model.fetched,
        recovered=model.recovered,
        failure=model.failure,
        started_at=model.started_at,
        finished_at=model.finished_at,
    )


def reconciliation_run_to_model(run: ReconciliationRun) -> ReconciliationRunModel:
    model = ReconciliationRunModel(
        id=run.id, trigger=run.trigger, cursor_from=run.cursor_from, started_at=run.started_at
    )
    update_reconciliation_run_model(run, model)
    return model


def update_reconciliation_run_model(run: ReconciliationRun, model: ReconciliationRunModel) -> None:
    # The trigger, the start and its cursor are fixed when the run starts; the rest moves with its end.
    model.status = run.status
    model.cursor_to = run.cursor_to
    model.fetched = run.fetched
    model.recovered = run.recovered
    model.failure = run.failure
    model.finished_at = run.finished_at


def reconciliation_item_to_model(item: ReconciliationItemEntry) -> ReconciliationItemModel:
    return ReconciliationItemModel(
        id=item.id,
        run_id=item.run_id,
        event_id=item.event_id,
        event_type=item.event_type,
        operator_payment_id=item.operator_payment_id,
        top_up_id=item.top_up_id,
        amount=item.amount,
        action=item.action,
        created_at=item.created_at,
    )


def reconciliation_item_view(model: ReconciliationItemModel) -> ReconciliationItemView:
    return ReconciliationItemView(
        id=model.id,
        run_id=model.run_id,
        event_id=model.event_id,
        event_type=model.event_type,
        operator_payment_id=model.operator_payment_id,
        top_up_id=model.top_up_id,
        amount=model.amount,
        action=model.action,
        created_at=model.created_at,
    )
