"""Fault rules of the panel: ``/v1/fault-rules`` by the merchant's key (D-0025).

A rule applies to events written after it; deleting is soft: the rule stops applying and leaves the list.
"""

import uuid
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends, Response, status

from kit.http.errors import error_responses
from kit.http.paging import offset_page_request
from kit.pagination import OffsetPageRequest
from paymock.application.use_cases.faults import CreateFaultRule, DeleteFaultRule, ListFaultRules
from paymock.domain.errors import FaultRuleInvalidError, FaultRuleNotFoundError, PaymentNotFoundError
from paymock.presentation.http.merchant import MERCHANT_ERRORS
from paymock.presentation.http.schemas import FaultRuleIn, FaultRuleOut, FaultRulePageOut

router = APIRouter(prefix="/fault-rules", tags=["fault-rules"], route_class=DishkaRoute)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=FaultRuleOut,
    responses=error_responses(*MERCHANT_ERRORS, FaultRuleInvalidError, PaymentNotFoundError),
)
async def create_fault_rule(body: FaultRuleIn, create: FromDishka[CreateFaultRule]) -> FaultRuleOut:
    """Order a failure of webhook delivery: ``deliver`` as usual, ``drop`` without attempts, ``delay`` by ``delay_s``.

    The most specific matching rule applies (a payment above a type), then the oldest; it spends one of ``remaining``.
    """
    rule = await create(
        mode=body.mode,
        delay_s=body.delay_s,
        remaining=body.remaining,
        event_type=body.event_type,
        payment_id=body.payment_id,
    )
    return FaultRuleOut.of(rule)


@router.get("", response_model=FaultRulePageOut, responses=error_responses(*MERCHANT_ERRORS))
async def list_fault_rules(
    page: Annotated[OffsetPageRequest, Depends(offset_page_request)],
    list_rules: FromDishka[ListFaultRules],
) -> FaultRulePageOut:
    """Live rules, newest first; spent ones stay with ``remaining`` 0."""
    return FaultRulePageOut.of(await list_rules(page))


@router.delete(
    "/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=error_responses(*MERCHANT_ERRORS, FaultRuleNotFoundError),
)
async def delete_fault_rule(rule_id: uuid.UUID, delete: FromDishka[DeleteFaultRule]) -> Response:
    """Take a rule off: it no longer applies. A deleted or unknown rule is ``fault_rule_not_found``."""
    await delete(rule_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
