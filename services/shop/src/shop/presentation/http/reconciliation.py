"""The shop's panel of the reconciliation: ``/v1/reconciliation/runs`` under the panel key (D-0033, D-0034).

Thin: parse, call one use case, shape the answer. A manual run runs in the request and answers its end: 201 whether it
succeeded or failed — the run is written either way.
"""

import uuid
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends, status

from kit.errors import BusyError
from kit.http.errors import error_responses
from kit.http.paging import offset_page_request
from kit.pagination import OffsetPageRequest
from shop.application.use_cases.queries import GetReconciliationRun, ListReconciliationItems, ListReconciliationRuns
from shop.application.use_cases.reconciliation import StartReconciliation
from shop.domain.errors import ReconciliationInProgressError, ReconciliationRunNotFoundError
from shop.domain.reconciliation import ReconciliationAction
from shop.presentation.http.panel import PANEL_ERRORS
from shop.presentation.http.schemas import ReconciliationItemPageOut, ReconciliationRunOut, ReconciliationRunPageOut

router = APIRouter(prefix="/reconciliation/runs", tags=["reconciliation"], route_class=DishkaRoute)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ReconciliationRunOut,
    responses=error_responses(*PANEL_ERRORS, ReconciliationInProgressError, BusyError),
)
async def start_run(start: FromDishka[StartReconciliation]) -> ReconciliationRunOut:
    """Reconcile now: read the operator's feed from the cursor to its end and settle what the webhook missed.

    Answers the run's end, ``succeeded`` or ``failed``; ``reconciliation_in_progress`` (409) names the live run.
    """
    return ReconciliationRunOut.of(await start())


@router.get("", response_model=ReconciliationRunPageOut, responses=error_responses(*PANEL_ERRORS))
async def list_runs(
    page: Annotated[OffsetPageRequest, Depends(offset_page_request)],
    list_runs: FromDishka[ListReconciliationRuns],
) -> ReconciliationRunPageOut:
    """Every run, newest first."""
    return ReconciliationRunPageOut.of(await list_runs(page))


@router.get(
    "/{run_id}",
    response_model=ReconciliationRunOut,
    responses=error_responses(*PANEL_ERRORS, ReconciliationRunNotFoundError),
)
async def get_run(run_id: uuid.UUID, get: FromDishka[GetReconciliationRun]) -> ReconciliationRunOut:
    return ReconciliationRunOut.of(await get(run_id))


@router.get(
    "/{run_id}/items",
    response_model=ReconciliationItemPageOut,
    responses=error_responses(*PANEL_ERRORS, ReconciliationRunNotFoundError),
)
async def list_items(
    run_id: uuid.UUID,
    page: Annotated[OffsetPageRequest, Depends(offset_page_request)],
    list_items: FromDishka[ListReconciliationItems],
    action: ReconciliationAction | None = None,
) -> ReconciliationItemPageOut:
    """What the run did with each event it read, in the order it did it; ``action=recovered`` — what it recovered."""
    return ReconciliationItemPageOut.of(await list_items(run_id, action, page))
