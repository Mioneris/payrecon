"""Reconciliation with the operator's feed: the shop reads the events itself and settles what its webhook missed.

One use case for the schedule and the panel's button (D-0004, D-0034). A run takes the cursor under its row lock, reads
the feed outside transactions page by page and settles every event in a unit of work of its own, by the same step as
the webhook (``SettleTopUp``, I4). Its end moves the cursor only when every event was settled: a run that failed
leaves it, and the next run reads the same stretch again, which is safe because settling is idempotent (I2).

The inbox of the webhook is not touched: a webhook that comes after the recovery stays ``late``, not ``duplicate``.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

from kit.errors import AppError
from kit.ids import Clock, IdGenerator
from kit.uow import UnitOfWork
from shop.application.ports import (
    FeedEvent,
    InboxMarks,
    OperatorRejectedError,
    PanelAccess,
    PaymentOperator,
    PaymentOutcome,
    ReconciliationCursor,
    ReconciliationItemEntry,
    ReconciliationItems,
    ReconciliationRunRepository,
)
from shop.application.use_cases.commands import PaymentReport, SettlementOutcome, SettleTopUp, payment_report
from shop.application.views import ReconciliationRunView
from shop.domain.errors import OperatorUnavailableError, ReconciliationInProgressError
from shop.domain.reconciliation import (
    ReconciliationAction,
    ReconciliationFailure,
    ReconciliationRun,
    ReconciliationTrigger,
    fresh_cutoff,
)
from shop.domain.top_up import CreditedVia

logger = logging.getLogger(__name__)

APPLIED_ACTIONS: Final = {
    PaymentOutcome.SUCCEEDED: ReconciliationAction.RECOVERED,
    PaymentOutcome.FAILED: ReconciliationAction.MARKED_FAILED,
    PaymentOutcome.EXPIRED: ReconciliationAction.MARKED_EXPIRED,
}
"""What a run did, when its settlement moved the top-up, by what the operator reported."""

EFFECTS: Final = frozenset(APPLIED_ACTIONS.values())


@dataclass(frozen=True, slots=True, kw_only=True)
class ReconciliationPolicy:
    """How a run reads the feed (B8, an assumption of the task): the settings give it.

    ``grace`` — the schedule leaves younger events to their webhook; ``overlap`` — events re-read behind the cursor;
    ``page_size`` and ``max_pages`` bound one run, the tail goes to the next; ``lease`` — how long a live run may stay
    live before a new start takes its process for dead.
    """

    grace: timedelta
    overlap: int
    page_size: int
    max_pages: int
    lease: timedelta


@dataclass(slots=True)
class _Tally:
    """What the reading has come to: the next position, events read, events whose money the run credited."""

    position: int
    fetched: int = 0
    recovered: int = 0
    failure: ReconciliationFailure | None = None


class ReconcilePayments:
    """One run of the reconciliation; ``None`` when the schedule finds a run live (the next tick tries again)."""

    def __init__(  # noqa: PLR0913 - dependencies are injected one by one
        self,
        *,
        uow: UnitOfWork,
        cursor: ReconciliationCursor,
        runs: ReconciliationRunRepository,
        items: ReconciliationItems,
        operator: PaymentOperator,
        settle: SettleTopUp,
        ids: IdGenerator,
        clock: Clock,
        policy: ReconciliationPolicy,
    ) -> None:
        self._uow = uow
        self._cursor = cursor
        self._runs = runs
        self._items = items
        self._operator = operator
        self._settle = settle
        self._ids = ids
        self._clock = clock
        self._policy = policy

    async def __call__(self, trigger: ReconciliationTrigger) -> ReconciliationRunView | None:
        run = await self._start(trigger)
        if run is None:
            return None
        log = {"run_id": str(run.id), "trigger": str(trigger)}
        cutoff = fresh_cutoff(trigger=trigger, now=run.started_at, grace=self._policy.grace)
        try:
            tally = await self._read(run, cutoff)
        except Exception:
            # A defect, or the store gone: the run ends ``failed`` now instead of holding every run off for its lease.
            logger.exception("reconciliation run broke off", extra=log)
            await self._finish(run.id, _Tally(position=run.cursor_from, failure=ReconciliationFailure.EVENT_FAILED))
            raise
        view = await self._finish(run.id, tally)
        logger.info(
            "reconciliation run ended",
            extra={**log, "status": str(view.status), "fetched": view.fetched, "recovered": view.recovered},
        )
        return view

    async def _start(self, trigger: ReconciliationTrigger) -> ReconciliationRun | None:
        async with self._uow:
            # The cursor's lock serializes starts: the live run is looked at and replaced by one start at a time.
            position = await self._cursor.lock()
            live = await self._runs.get_running(for_update=True)
            now = self._clock.now()
            if live is not None and live.is_stale(now=now, lease=self._policy.lease):
                logger.warning(
                    "reconciliation run outlived its lease, abandoned",
                    extra={"run_id": str(live.id), "started_at": live.started_at.isoformat()},
                )
                live.abandon(now=now)
                await self._runs.save(live)
            elif live is not None:
                if trigger is ReconciliationTrigger.MANUAL:
                    raise ReconciliationInProgressError(extra={"run_id": str(live.id)})
                logger.info("reconciliation run is live, the scheduled one skipped", extra={"run_id": str(live.id)})
                return None
            run = ReconciliationRun.start(id=self._ids.new_id(), trigger=trigger, cursor_from=position, now=now)
            await self._runs.add(run)
        return run

    async def _read(self, run: ReconciliationRun, cutoff: datetime | None) -> _Tally:
        offset = max(0, run.cursor_from - self._policy.overlap)
        tally = _Tally(position=offset)
        for page_number in range(self._policy.max_pages):
            try:
                page = await self._operator.list_events(offset=tally.position, limit=self._policy.page_size)
            except OperatorUnavailableError:
                tally.failure = ReconciliationFailure.OPERATOR_UNAVAILABLE
                return tally
            except OperatorRejectedError as error:
                logger.warning("operator refused the feed", extra={"response_code": error.status_code})
                tally.failure = ReconciliationFailure.OPERATOR_REJECTED
                return tally
            if page_number == 0 and page.total < run.cursor_from:
                # The feed only grows (D-0017): a shorter one is another feed, and the cursor means nothing in it.
                logger.error(
                    "operator feed is behind the cursor", extra={"total": page.total, "cursor": run.cursor_from}
                )
                tally.failure = ReconciliationFailure.FEED_BEHIND_CURSOR
                return tally
            for item in page.items:
                if cutoff is not None and item.created_at > cutoff:
                    # Its webhook may be on its way; the cursor stops before it, the next run takes it.
                    return tally
                await self._settle_one(run, item, tally)
            if len(page.items) < self._policy.page_size:
                return tally
        return tally

    async def _settle_one(self, run: ReconciliationRun, item: FeedEvent, tally: _Tally) -> None:
        event = item.event
        behind_cursor = tally.position < run.cursor_from
        tally.position += 1
        tally.fetched += 1
        try:
            async with self._uow:
                report = payment_report(event)
                action = await self._action(report, run.id)
                # Behind the cursor a run that succeeded has listed the event already: only an effect it missed is new.
                if not behind_cursor or action in EFFECTS:
                    await self._items.add(
                        ReconciliationItemEntry(
                            id=self._ids.new_id(),
                            run_id=run.id,
                            event_id=event.event_id,
                            event_type=event.type,
                            operator_payment_id=event.payment_id,
                            top_up_id=_top_up_of(report, action),
                            amount=event.amount,
                            action=action,
                            created_at=self._clock.now(),
                        )
                    )
        except AppError:
            # Nothing of the event was written; the run ends failed and the cursor stays, so the next run tries again.
            logger.warning(
                "operator event not settled, the next run tries again",
                exc_info=True,
                extra={"run_id": str(run.id), "event_id": str(event.event_id)},
            )
            tally.failure = ReconciliationFailure.EVENT_FAILED
            return
        if action is ReconciliationAction.RECOVERED:
            tally.recovered += 1

    async def _action(self, report: PaymentReport | None, run_id: uuid.UUID) -> ReconciliationAction:
        if report is None:
            return ReconciliationAction.UNKNOWN_PAYMENT
        settled = await self._settle(report, credited_via=CreditedVia.RECONCILIATION, run_id=run_id)
        if settled is SettlementOutcome.NOT_OURS:
            return ReconciliationAction.UNKNOWN_PAYMENT
        if settled is SettlementOutcome.LATE:
            return ReconciliationAction.ALREADY_APPLIED
        return APPLIED_ACTIONS[report.outcome]

    async def _finish(self, run_id: uuid.UUID, tally: _Tally) -> ReconciliationRunView:
        async with self._uow:
            # The cursor first, as at the start: one lock order everywhere.
            position = await self._cursor.lock()
            run = await self._runs.get(run_id, for_update=True)
            if run is None:
                msg = f"reconciliation run {run_id} vanished"
                raise RuntimeError(msg)
            now = self._clock.now()
            if tally.failure is not None:
                ended = run.fail(failure=tally.failure, fetched=tally.fetched, recovered=tally.recovered, now=now)
            else:
                # The run's end never falls behind its start: what lies behind was settled by the runs before it.
                cursor_to = max(run.cursor_from, tally.position)
                ended = run.succeed(cursor_to=cursor_to, fetched=tally.fetched, recovered=tally.recovered, now=now)
                if ended:
                    await self._cursor.move(max(position, cursor_to), now=now)
            if ended:
                await self._runs.save(run)
            else:
                logger.warning(
                    "reconciliation run was abandoned while it ran, its result not written",
                    extra={"run_id": str(run_id), "status": str(run.status)},
                )
        return ReconciliationRunView.of(run)


def _top_up_of(report: PaymentReport | None, action: ReconciliationAction) -> uuid.UUID | None:
    # An unknown payment names no top-up: the report's id may be no top-up of the shop at all.
    if report is None or action is ReconciliationAction.UNKNOWN_PAYMENT:
        return None
    return report.top_up_id


class StartReconciliation:
    """The panel's «reconcile now»: a manual run, in the request, answered with its end (D-0034)."""

    def __init__(self, access: PanelAccess, reconcile: ReconcilePayments) -> None:
        self._access = access
        self._reconcile = reconcile

    async def __call__(self) -> ReconciliationRunView:
        await self._access.check()
        view = await self._reconcile(ReconciliationTrigger.MANUAL)
        if view is None:
            msg = "a manual run is never skipped: a live run refuses it with an error"
            raise RuntimeError(msg)
        return view


class PurgeInboxMarks:
    """Periodic: delete one batch of the inbox marks older than the retention (D-0030)."""

    def __init__(self, marks: InboxMarks, *, retention: timedelta, batch: int) -> None:
        self._marks = marks
        self._retention = retention
        self._batch = batch

    async def __call__(self) -> int:
        purged = await self._marks.purge(older_than=self._retention, batch=self._batch)
        if purged:
            logger.info("inbox marks purged", extra={"purged": purged})
        return purged
