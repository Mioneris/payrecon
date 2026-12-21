"""limit/offset paging of the paymock event feed (P1-P5 of scratchpad-paymock-payments § Design, D-0018, rule
.claude/rules/pagination.md; S1: written before the code).

The feed only grows, and its visible part is always a prefix (M12): a window `offset/limit` read once stays the same
rows forever after, which is what the exact checks below lean on.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from qa.kit import assertions as a
from qa.kit.http import Api
from qa.support import paymock

MAX_OFFSET = 2**31 - 1
FEED_IDS = "SELECT id FROM paymock.events ORDER BY seq OFFSET %s LIMIT %s"
FEED_COUNT = "SELECT count(*) AS total FROM paymock.events"


def _feed_with_at_least(request: pytest.FixtureRequest, cleanup: Any, case: Any, n: int) -> Api:
    """The merchant's client, once the feed holds at least `n` events (a fresh stand starts with none)."""
    merchant = paymock.merchant(request, cleanup)
    browser = paymock.client(request, cleanup)
    missing = n - paymock.feed_total(merchant)
    for _ in range(max(missing, 0)):
        paymock.confirm(browser, paymock.new_payment(merchant, case), paymock.CARD_SUCCESS)
    return merchant


def test_c1_default_page_is_the_first_twenty(request, cleanup, case):
    """P1: without parameters — {items, total, limit: 20, offset: 0}, twenty events when there are more."""
    merchant = _feed_with_at_least(request, cleanup, case, 21)

    body = a.status(merchant.get(paymock.EVENTS), 200)

    assert set(body) == paymock.PAGE_FIELDS, f"page envelope: {body!r}"
    assert (body["limit"], body["offset"]) == (20, 0)
    assert len(a.is_list(body, "items")) == 20
    assert body["total"] >= 21


def test_c2_window_is_exactly_the_stored_rows_in_seq_order(request, cleanup, case, stand_db):
    """P1, P4: limit and offset echo the request; the window is the feed's rows at those positions, seq ASC."""
    merchant = _feed_with_at_least(request, cleanup, case, 12)

    body = paymock.feed_page(merchant, 7, 3)

    assert [item["id"] for item in body["items"]] == [str(row["id"]) for row in stand_db.all(FEED_IDS, (3, 7))]


def test_c3_total_counts_the_whole_feed_whatever_the_window(request, cleanup, case, stand_db):
    """P3: total is the number of events in the feed, the same for any limit/offset (bounded by the store's count
    read around the call: parallel tests append)."""
    merchant = _feed_with_at_least(request, cleanup, case, 3)

    for limit, offset in ((1, 0), (100, 0), (5, 2), (1, MAX_OFFSET)):
        before = stand_db.scalar(FEED_COUNT)
        total = a.field(paymock.feed_page(merchant, limit, offset), "total")
        after = stand_db.scalar(FEED_COUNT)
        assert before <= total <= after, f"limit={limit} offset={offset}: total {total} outside [{before}, {after}]"


@pytest.mark.parametrize(("limit", "offset"), [(1, 0), (100, 0), (1, MAX_OFFSET), (100, MAX_OFFSET)])
def test_c4_bounds_are_accepted(request, cleanup, case, limit, offset):
    """P2: 1..100 and 0..2147483647 are inside the range; past the end the page is empty (P5)."""
    merchant = _feed_with_at_least(request, cleanup, case, 1)

    body = paymock.feed_page(merchant, limit, offset)

    if offset == MAX_OFFSET:
        assert body["items"] == []
    else:  # parallel tests append between the count and the window: only the bounds are exact
        assert 1 <= len(body["items"]) <= limit


def test_c5_offset_past_the_end_is_an_empty_page_with_the_total(request, cleanup, case, stand_db):
    """P5: offset >= total — 200, items [], total still the feed's size."""
    merchant = _feed_with_at_least(request, cleanup, case, 1)
    beyond = stand_db.scalar(FEED_COUNT) + 10_000

    body = paymock.feed_page(merchant, 20, beyond)

    assert body["items"] == []
    assert 1 <= body["total"] < beyond


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"limit": 0}, id="limit_0"),
        pytest.param({"limit": 101}, id="limit_101"),
        pytest.param({"limit": -1}, id="limit_negative"),
        pytest.param({"limit": "abc"}, id="limit_not_int"),
        pytest.param({"limit": "1.5"}, id="limit_fraction"),
        pytest.param({"offset": -1}, id="offset_negative"),
        pytest.param({"offset": "abc"}, id="offset_not_int"),
        pytest.param({"offset": "1.5"}, id="offset_fraction"),
        pytest.param({"offset": MAX_OFFSET + 1}, id="offset_past_int32"),
    ],
)
def test_c6_out_of_range_paging_is_validation_failed(request, cleanup, params):
    """P2: outside 1..100 / 0..2147483647 or not an integer — validation_failed, no page."""
    merchant = paymock.merchant(request, cleanup)
    a.status(merchant.get(paymock.payment_path(uuid.uuid4())), 404)  # the merchant API is there: a 422 is not a 404

    body = a.error(merchant.get(paymock.EVENTS, params=params), "validation")

    assert "items" not in body
