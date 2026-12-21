"""Domain <-> ORM rows. The only place that knows both shapes."""

from shop.domain.account import Account
from shop.domain.ledger import LedgerEntry
from shop.domain.money import Money
from shop.domain.order import Order
from shop.domain.product import Product
from shop.infrastructure.persistence.models import AccountModel, LedgerEntryModel, OrderModel, ProductModel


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
