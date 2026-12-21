"""Commands of the shop.

A command that writes is one unit of work. The actor is resolved before the transaction (a bad token costs no
database round trip); everything the write relies on is read inside it, because the unit of work refuses a session
that a read has already put into a transaction. A call to the payment operator never runs inside a transaction: the
top-up is written before it and updated after it, each in a short unit of work of its own. No outbox: an order's
facts have no consumer yet (D-0004).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from kit.authz import CurrentPrincipal, Scope
from kit.ids import Clock, IdGenerator
from kit.inbox import EventInbox
from kit.uow import UnitOfWork
from shop.application.ports import (
    AccessTokens,
    AccountRepository,
    CustomerQueries,
    LedgerRepository,
    OperatorEvent,
    OperatorPayment,
    OperatorRejectedError,
    OrderRepository,
    PaymentOperator,
    PaymentOutcome,
    ProductRepository,
    TopUpRepository,
    WebhookJournal,
    WebhookJournalEntry,
)
from shop.application.views import LoginView, OrderView, TopUpCreatedView, TopUpView, WebhookAckView, WebhookOutcome
from shop.domain.account import Account
from shop.domain.errors import (
    AccountNotFoundError,
    CustomerNotFoundError,
    IdempotencyKeyReusedError,
    OrderNotFoundError,
    ProductNotFoundError,
    WebhookSignatureInvalidError,
)
from shop.domain.money import Money
from shop.domain.order import Order, OrderStatus
from shop.domain.top_up import CreditedVia, TopUp, TopUpStatus

logger = logging.getLogger(__name__)

# The inbox consumer of the operator's webhook: its marks are the events the receiver has applied.
OPERATOR_WEBHOOK_CONSUMER: Final = "operator-webhook"


class PlaceOrder:
    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        products: ProductRepository,
        orders: OrderRepository,
        principal: CurrentPrincipal,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._products = products
        self._orders = orders
        self._principal = principal
        self._ids = ids
        self._clock = clock

    async def __call__(self, product_id: uuid.UUID) -> OrderView:
        actor = await self._principal.get()
        async with self._uow:
            product = await self._products.get(product_id)
            if product is None:
                raise ProductNotFoundError(extra={"product_id": str(product_id)})
            # The amount comes from the catalog, never from the client.
            order = Order.place(
                order_id=self._ids.new_id(),
                customer_id=actor.user_id,
                product=product,
                now=self._clock.now(),
            )
            await self._orders.add(order)
        return OrderView.of(order)


class PayOrder:
    """Pay one's own order from the balance: one debit entry, the balance lowered, the order paid — or nothing at all.

    Idempotent by the order: paying a paid order answers it as it is and writes nothing (I3). The account row is locked
    first and the order second, in every command, so two payments from one balance run one after the other (I1, R7 of
    the spec); a lock not granted within the store's ``lock_timeout`` ends as ``BusyError`` from the unit of work.
    """

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        accounts: AccountRepository,
        orders: OrderRepository,
        ledger: LedgerRepository,
        principal: CurrentPrincipal,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._accounts = accounts
        self._orders = orders
        self._ledger = ledger
        self._principal = principal
        self._ids = ids
        self._clock = clock

    async def __call__(self, order_id: uuid.UUID) -> OrderView:
        actor = await self._principal.get()
        async with self._uow:
            account = await self._accounts.get_for_customer(actor.user_id, for_update=True)
            if account is None:
                raise AccountNotFoundError(extra={"customer_id": str(actor.user_id)})
            # The owner is part of the locking read: someone else's order is neither returned nor waited for.
            order = await self._orders.get(order_id, Scope.owned_by(actor.user_id), for_update=True)
            if order is None:
                raise OrderNotFoundError(extra={"order_id": str(order_id)})
            if order.status is OrderStatus.UNPAID:
                now = self._clock.now()
                # The entry id is taken under the account lock: id order of an account's entries is their order.
                entry = account.debit(order.amount, order_id=order.id, entry_id=self._ids.new_id(), now=now)
                await self._ledger.add(entry)
                await self._accounts.save(account)
                order.pay(now)
                await self._orders.save(order)
        return OrderView.of(order)


class CreateTopUp:
    """Start a top-up of the actor's balance: the top-up in the shop, then the operator's payment for it.

    Idempotent by the customer's key: a repeat with the same sum answers the same top-up and payment (``replayed``),
    another sum is ``IdempotencyKeyReusedError``. Tx1 makes the top-up ``created``; the operator is called outside any
    transaction with the top-up's id as its key and reference, so a repeat after a lost answer finds the same payment;
    Tx2 records the payment (``pending``). ``OperatorUnavailableError`` leaves the top-up ``created`` and goes to the
    client as 503: the same request is safe to repeat. A refusal of the operator fails the top-up — an answer, not an
    error. The status answered is the shop's only (D-0010).
    """

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        top_ups: TopUpRepository,
        operator: PaymentOperator,
        principal: CurrentPrincipal,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._top_ups = top_ups
        self._operator = operator
        self._principal = principal
        self._ids = ids
        self._clock = clock

    async def __call__(self, *, amount: Decimal, idempotency_key: str) -> TopUpCreatedView:
        actor = await self._principal.get()
        # The limits are checked before any write: a refused sum leaves no row and makes no payment.
        candidate = TopUp.create(
            id=self._ids.new_id(),
            customer_id=actor.user_id,
            idempotency_key=idempotency_key,
            amount=Money(amount),
            now=self._clock.now(),
        )
        top_up, replayed = await self._make(candidate)
        payment: OperatorPayment | None = None
        if top_up.status is TopUpStatus.CREATED:
            top_up, payment = await self._open_payment(top_up)
        elif top_up.status is TopUpStatus.PENDING and top_up.operator_payment_id is not None:
            # The secret is not stored (D-0031): a repeat asks the operator for it again.
            payment = await self._operator.get_payment(top_up.operator_payment_id)
        # A finished top-up has no payment left to confirm: its secret would only invite a doomed attempt.
        secret = payment.client_secret if payment is not None and not top_up.is_final else None
        return TopUpCreatedView(
            top_up=TopUpView.of(top_up),
            payment_id=top_up.operator_payment_id,
            client_secret=secret,
            replayed=replayed,
        )

    async def _make(self, candidate: TopUp) -> tuple[TopUp, bool]:
        """Tx1: the new top-up, or the one the key already made with the same sum; whether it was made before."""
        async with self._uow:
            if await self._top_ups.add_if_absent(candidate):
                return candidate, False
            stored = await self._top_ups.get_by_key(candidate.customer_id, candidate.idempotency_key)
        if stored is None:
            # ON CONFLICT yielded to a row the next statement cannot find: top-ups are never deleted, so a defect.
            msg = f"top-up of idempotency key {candidate.idempotency_key!r} conflicted but is not stored"
            raise RuntimeError(msg)
        if stored.amount != candidate.amount:
            raise IdempotencyKeyReusedError(extra={"idempotency_key": candidate.idempotency_key})
        return stored, True

    async def _open_payment(self, top_up: TopUp) -> tuple[TopUp, OperatorPayment | None]:
        """The operator's payment for a ``created`` top-up, then Tx2: ``pending`` with it, or ``failed`` on refusal."""
        reference = str(top_up.id)
        try:
            payment = await self._operator.create_payment(
                idempotency_key=reference, merchant_reference=reference, amount=top_up.amount
            )
        except OperatorRejectedError as refused:
            # With the shop's own limits the operator has no reason to refuse: a defect of configuration, not of input.
            logger.error(  # noqa: TRY400 - an answer of the operator, not an exception of ours: no traceback to keep
                "operator refused the payment of a top-up",
                extra={"top_up_id": reference, "response_code": refused.status_code},
            )
            return await self._settle_locally(top_up.id, payment_id=None), None
        return await self._settle_locally(top_up.id, payment_id=payment.id), payment

    async def _settle_locally(self, top_up_id: uuid.UUID, *, payment_id: uuid.UUID | None) -> TopUp:
        """Tx2: record the payment, or the refusal when there is none.

        A top-up that moved meanwhile (a webhook came first, a parallel repeat did it) stays as it is.
        """
        async with self._uow:
            top_up = await self._top_ups.get(top_up_id, for_update=True)
            if top_up is None:
                msg = f"top-up {top_up_id} made in this request is not stored"
                raise RuntimeError(msg)
            now = self._clock.now()
            moved = (
                top_up.mark_pending(payment_id=payment_id, now=now)
                if payment_id is not None
                else top_up.fail(payment_id=None, now=now)
            )
            if moved:
                await self._top_ups.save(top_up)
        return top_up


class SettlementOutcome(StrEnum):
    APPLIED = "applied"
    LATE = "late"
    NOT_OURS = "not_ours"


@dataclass(frozen=True, slots=True, kw_only=True)
class PaymentReport:
    """What the operator reports about the payment of a top-up: by a webhook now, by reconciliation later (I4)."""

    top_up_id: uuid.UUID
    payment_id: uuid.UUID
    outcome: PaymentOutcome
    amount: Decimal
    currency: str


def payment_report(event: OperatorEvent) -> PaymentReport | None:
    """What an operator's event reports about a top-up of the shop; ``None`` — not about one.

    ``None`` is an unknown type, or a payment whose merchant reference is no top-up's id. Shared by every channel that
    reads events (I4): the webhook and the reconciliation tell the same events apart the same way.
    """
    log = {"event_id": str(event.event_id), "type": event.type, "merchant_reference": event.merchant_reference}
    if event.outcome is None:
        logger.warning("operator event of an unknown type", extra=log)
        return None
    try:
        top_up_id = uuid.UUID(event.merchant_reference)
    except ValueError:
        logger.warning("operator event names no top-up of the shop", extra=log)
        return None
    return PaymentReport(
        top_up_id=top_up_id,
        payment_id=event.payment_id,
        outcome=event.outcome,
        amount=event.amount,
        currency=event.currency,
    )


class SettleTopUp:
    """Apply the operator's report to a top-up, inside the caller's unit of work: one path for every channel (I4).

    ``succeeded`` credits the balance once (I2): the account is locked first and the top-up second, as in
    ``PayOrder``; under both locks a final top-up is ``late`` and nothing moves, otherwise one ``topup_credit`` entry
    is written and the top-up is ``succeeded`` by ``credited_via``. ``failed`` and ``expired`` lock the top-up only.
    A report about no top-up of the shop, of another sum or of another payment is ``not_ours``: repeating it will not
    make it fit.
    """

    def __init__(
        self,
        *,
        accounts: AccountRepository,
        top_ups: TopUpRepository,
        ledger: LedgerRepository,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._accounts = accounts
        self._top_ups = top_ups
        self._ledger = ledger
        self._ids = ids
        self._clock = clock

    async def __call__(
        self, report: PaymentReport, *, credited_via: CreditedVia, run_id: uuid.UUID | None = None
    ) -> SettlementOutcome:
        """``run_id`` names the reconciliation run that settles the report; the webhook gives none."""
        log = {"top_up_id": str(report.top_up_id), "payment_id": str(report.payment_id)}
        # Unlocked: whose top-up it is decides which account to lock first; the owner and the sum never change.
        found = await self._top_ups.get(report.top_up_id)
        if found is None or not found.matches(report.amount, report.currency):
            logger.warning("operator report fits no top-up", extra={**log, "found": found is not None})
            return SettlementOutcome.NOT_OURS
        account = await self._lock_account(found) if report.outcome is PaymentOutcome.SUCCEEDED else None
        top_up = await self._top_ups.get(report.top_up_id, for_update=True)
        if top_up is None:
            msg = f"top-up {report.top_up_id} vanished under its lock"
            raise RuntimeError(msg)
        if top_up.operator_payment_id not in {None, report.payment_id}:
            logger.warning("operator report names another payment of the top-up", extra=log)
            return SettlementOutcome.NOT_OURS
        if top_up.is_final:
            logger.info("operator report about a finished top-up", extra={**log, "status": str(top_up.status)})
            return SettlementOutcome.LATE
        now = self._clock.now()
        if account is not None:
            await self._credit(account, top_up, report, credited_via=credited_via, run_id=run_id, now=now)
        elif report.outcome is PaymentOutcome.FAILED:
            top_up.fail(payment_id=report.payment_id, now=now)
        else:
            top_up.expire(payment_id=report.payment_id, now=now)
        await self._top_ups.save(top_up)
        return SettlementOutcome.APPLIED

    async def _lock_account(self, top_up: TopUp) -> Account:
        account = await self._accounts.get_for_customer(top_up.customer_id, for_update=True)
        if account is None:
            raise AccountNotFoundError(extra={"customer_id": str(top_up.customer_id)})
        return account

    async def _credit(  # noqa: PLR0913 - the report and how it is credited
        self,
        account: Account,
        top_up: TopUp,
        report: PaymentReport,
        *,
        credited_via: CreditedVia,
        run_id: uuid.UUID | None,
        now: datetime,
    ) -> None:
        entry = account.credit(top_up.amount, top_up_id=top_up.id, entry_id=self._ids.new_id(), now=now)
        if not await self._ledger.add_if_absent(entry):
            # A credit of a top-up that is not final yet: the status and the ledger disagree — a defect.
            msg = f"top-up {top_up.id} is {top_up.status} but its credit is stored"
            raise RuntimeError(msg)
        await self._accounts.save(account)
        top_up.succeed(credited_via=credited_via, payment_id=report.payment_id, now=now, run_id=run_id)


class ReceiveOperatorWebhook:
    """Take one request of the operator's webhook: its signature, its event, the effect, a journal row (D-0030).

    The signature is checked over the raw body before anything in it is read. A request it does not prove is
    journaled in a transaction of its own and refused (``WebhookSignatureInvalidError``). A signed event is applied in
    one unit of work with its inbox mark and its journal row: a repeat of the event is ``duplicate``, an event that
    fits no top-up is ``rejected``, one about a finished top-up is ``late`` — answers, not errors, so the operator does
    not send them again.
    """

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        operator: PaymentOperator,
        inbox: EventInbox,
        journal: WebhookJournal,
        settle: SettleTopUp,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._operator = operator
        self._inbox = inbox
        self._journal = journal
        self._settle = settle
        self._ids = ids
        self._clock = clock

    async def __call__(self, body: bytes, signature: str | None) -> WebhookAckView:
        try:
            event = self._operator.parse_event(body, signature)
        except WebhookSignatureInvalidError:
            # Nothing in the body is trusted: the row names no event, so a forged id takes no key of a real one.
            async with self._uow:
                await self._journal.add(self._entry(None, signature_ok=False, outcome=WebhookOutcome.REJECTED))
            raise
        async with self._uow:
            outcome = await self._apply(event)
            await self._journal.add(self._entry(event, signature_ok=True, outcome=outcome))
        return WebhookAckView(outcome=outcome)

    async def _apply(self, event: OperatorEvent | None) -> WebhookOutcome:
        if event is None:
            logger.warning("signed webhook body is not an event")
            return WebhookOutcome.REJECTED
        if not await self._inbox.accept(consumer=OPERATOR_WEBHOOK_CONSUMER, event_id=event.event_id):
            return WebhookOutcome.DUPLICATE
        report = payment_report(event)
        if report is None:
            return WebhookOutcome.REJECTED
        settled = await self._settle(report, credited_via=CreditedVia.WEBHOOK)
        return {
            SettlementOutcome.APPLIED: WebhookOutcome.APPLIED,
            SettlementOutcome.LATE: WebhookOutcome.LATE,
            SettlementOutcome.NOT_OURS: WebhookOutcome.REJECTED,
        }[settled]

    def _entry(
        self, event: OperatorEvent | None, *, signature_ok: bool, outcome: WebhookOutcome
    ) -> WebhookJournalEntry:
        return WebhookJournalEntry(
            id=self._ids.new_id(),
            event_id=event.event_id if event is not None else None,
            payment_id=event.payment_id if event is not None else None,
            type=event.type if event is not None else None,
            signature_ok=signature_ok,
            outcome=outcome,
            received_at=self._clock.now(),
        )


class DemoLogin:
    """Demo sign-in: any known customer gets a token in their name, with no secret to prove it (D-0005)."""

    def __init__(self, customers: CustomerQueries, tokens: AccessTokens) -> None:
        self._customers = customers
        self._tokens = tokens

    async def __call__(self, customer_id: uuid.UUID) -> LoginView:
        customer = await self._customers.get(customer_id)
        if customer is None:
            raise CustomerNotFoundError(extra={"customer_id": str(customer_id)})
        return LoginView(token=self._tokens.issue(customer.id), customer=customer)
