"""The panel of failures (D-0025: the merchant's key): fault rules and the delivery journal."""

import uuid

from kit.ids import Clock, IdGenerator
from kit.pagination import OffsetPage, OffsetPageRequest, offset_page
from kit.uow import UnitOfWork
from paymock.application.ports import (
    CurrentMerchant,
    DeliveryQueries,
    FaultRuleQueries,
    FaultRuleRepository,
    PaymentQueries,
)
from paymock.application.views import DeliveryView, FaultRuleView
from paymock.domain.errors import FaultRuleNotFoundError, PaymentNotFoundError
from paymock.domain.events import EventType
from paymock.domain.faults import FaultMode, FaultRule


class CreateFaultRule:
    """A rule is checked by the domain first; a rule of a payment names one of the merchant's payments."""

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        rules: FaultRuleRepository,
        payments: PaymentQueries,
        merchant: CurrentMerchant,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._rules = rules
        self._payments = payments
        self._merchant = merchant
        self._ids = ids
        self._clock = clock

    async def __call__(
        self,
        *,
        mode: FaultMode,
        delay_s: int | None,
        remaining: int | None,
        event_type: EventType | None,
        payment_id: uuid.UUID | None,
    ) -> FaultRuleView:
        merchant = await self._merchant.get()
        rule = FaultRule.create(
            rule_id=self._ids.new_id(),
            mode=mode,
            delay_s=delay_s,
            remaining=remaining,
            event_type=event_type,
            payment_id=payment_id,
            now=self._clock.now(),
        )
        async with self._uow:
            if payment_id is not None and await self._payments.get(payment_id, merchant.id) is None:
                raise PaymentNotFoundError(extra={"payment_id": str(payment_id)})
            await self._rules.add(rule)
        return FaultRuleView.of(rule)


class DeleteFaultRule:
    """Soft delete: the rule stops applying at once and leaves the list."""

    def __init__(self, *, uow: UnitOfWork, rules: FaultRuleRepository, merchant: CurrentMerchant, clock: Clock) -> None:
        self._uow = uow
        self._rules = rules
        self._merchant = merchant
        self._clock = clock

    async def __call__(self, rule_id: uuid.UUID) -> None:
        await self._merchant.get()
        async with self._uow:
            rule = await self._rules.get(rule_id, for_update=True)
            if rule is None:
                raise FaultRuleNotFoundError(extra={"rule_id": str(rule_id)})
            rule.delete(self._clock.now())
            await self._rules.save(rule)


class ListFaultRules:
    def __init__(self, queries: FaultRuleQueries, merchant: CurrentMerchant) -> None:
        self._queries = queries
        self._merchant = merchant

    async def __call__(self, page: OffsetPageRequest) -> OffsetPage[FaultRuleView]:
        await self._merchant.get()
        return offset_page(await self._queries.list(page), await self._queries.count(), page)


class ListDeliveries:
    """The journal: every delivery of the operator's one merchant (B14), or of one payment."""

    def __init__(self, queries: DeliveryQueries, merchant: CurrentMerchant) -> None:
        self._queries = queries
        self._merchant = merchant

    async def __call__(self, page: OffsetPageRequest, payment_id: uuid.UUID | None) -> OffsetPage[DeliveryView]:
        await self._merchant.get()
        return offset_page(await self._queries.list(page, payment_id), await self._queries.count(payment_id), page)
