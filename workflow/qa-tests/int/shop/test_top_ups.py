"""Top-ups through the shop's API: creating one with the operator's payment, the idempotent repeat, the limits, the
owner's status and list (R1-R9 of scratchpad-top-up-webhook § Design «Правила для S1»; D-0031, D-0032; S1: written
before the code).

Every creator is a customer of the test's own (`shop.own_customer`), so its list and the storage slices are exact under
xdist. Each test first asserts `shop.top_ups_served` — on a stand without the feature it fails there, on behaviour,
before any row of the test is seeded. A top-up made here has a real payment in qa-paymock (the stand's operator); the
payment's own expiry (TTL 5 s) comes back later as a webhook and may move the top-up to `expired`: the tests read the
status only right after the call that set it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from qa.kit import assertions as a
from qa.kit.db import StandDB
from qa.kit.http import Api
from qa.support import paymock, shop

AMOUNT = "25.50"
REPLAYED = "Idempotent-Replayed"


def _creator(api: Api, stand_db: StandDB, cleanup: Any, case: Any, suffix: str = "") -> tuple[uuid.UUID, Api]:
    customer = shop.own_customer(stand_db, cleanup, case.unique("customer_name", suffix))
    return customer, shop.as_customer(api, customer)


def _key(case: Any, suffix: str = "") -> str:
    return case.unique("idempotency_key", suffix or uuid.uuid4().hex[:8])


def _payments_of(stand_db: StandDB, top_up_id: str) -> list[dict[str, Any]]:
    """paymock's payments made for the top-up: the shop's merchant_reference is the top-up's id."""
    return stand_db.all(paymock.PAYMENTS_BY_REFERENCE, (top_up_id,))


def _moment(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    assert moment.tzinfo is not None, f"timestamp without a zone: {value!r}"
    return moment


# ---------------------------------------------------------------- R1: creating a top-up


def test_c1_create_answers_pending_with_the_operators_payment(api, stand_db, cleanup, case):
    """R1: 201 `pending` with the payment of qa-paymock made for it (reference = key = the top-up's id, the amount);
    one `top_ups` row holding the payment's id; `client_secret` is the payment's; no replay header."""
    shop.top_ups_served(api)
    customer, client = _creator(api, stand_db, cleanup, case)
    key = _key(case)

    inserted = [
        {
            "id": a.ANY,
            "customer_id": customer,
            "idempotency_key": key,
            "amount": Decimal(AMOUNT),
            "status": "pending",
            "operator_payment_id": a.ANY,
            "credited_via": None,
            "credited_at": None,
        }
    ]
    with a.db_diff(stand_db, shop.TOP_UPS_OF, (customer,), inserted=inserted):
        response = shop.create_top_up(client, AMOUNT, key)

    body = a.status(response, 201)
    assert REPLAYED.lower() not in {name.lower() for name in response.headers}, dict(response.headers)
    assert set(body) == shop.TOP_UP_CREATED_FIELDS, f"TopUpCreatedOut fields: {body!r}"
    assert (body["amount"], body["currency"], body["status"]) == (AMOUNT, "USD", "pending"), body
    assert (body["credited_via"], body["credited_at"]) == (None, None), body
    assert abs(datetime.now(UTC) - _moment(body["created_at"])) < timedelta(minutes=5), body

    row = stand_db.one(shop.TOP_UP_ROW, (uuid.UUID(body["id"]),))
    assert row["operator_payment_id"] == uuid.UUID(a.field(body, "payment_id")), (row, body)
    payment = stand_db.one(paymock.PAYMENT_ROW, (row["operator_payment_id"],))
    assert (payment["merchant_reference"], payment["idempotency_key"]) == (body["id"], body["id"]), payment
    a.money(payment["amount"], AMOUNT)
    assert payment["currency"] == "USD", payment
    assert body["client_secret"] == payment["client_secret"], "client_secret is not the payment's"
    assert _payments_of(stand_db, body["id"]) == [
        {
            "id": payment["id"],
            "idempotency_key": body["id"],
            "amount": Decimal(AMOUNT),
            "currency": "USD",
            "status": payment["status"],
        }
    ]


@pytest.mark.parametrize("amount", [shop.TOP_UP_MIN, shop.TOP_UP_MAX], ids=["min", "max"])
def test_c2_both_limits_are_top_ups(api, stand_db, cleanup, case, amount):
    """R5 (D-0032): the bounds themselves pass — 1.00 and 10 000.00 are pending top-ups with a payment of that sum."""
    shop.top_ups_served(api)
    _, client = _creator(api, stand_db, cleanup, case)

    body = a.status(shop.create_top_up(client, amount, _key(case)), 201)

    assert (body["amount"], body["status"]) == (amount, "pending"), body
    (payment,) = _payments_of(stand_db, body["id"])
    a.money(payment["amount"], amount)


# ---------------------------------------------------------------- R2-R4: the idempotency key


def test_c3_repeat_with_the_same_key_and_sum_is_the_same_top_up(api, stand_db, cleanup, case):
    """R2: the repeat answers 201 with the same top-up, payment and client_secret and `Idempotent-Replayed: true`;
    no second row, no second payment."""
    shop.top_ups_served(api)
    customer, client = _creator(api, stand_db, cleanup, case)
    key = _key(case)
    first = a.status(shop.create_top_up(client, AMOUNT, key), 201)

    with a.db_diff(stand_db, shop.TOP_UPS_OF, (customer,)):
        response = shop.create_top_up(client, AMOUNT, key)

    again = a.status(response, 201)
    assert response.headers.get(REPLAYED) == "true", dict(response.headers)
    assert set(again) == shop.TOP_UP_CREATED_FIELDS, again
    for name in ("id", "payment_id", "client_secret", "amount", "currency", "created_at"):
        assert again[name] == first[name], f"{name}: {again[name]!r} != {first[name]!r}"
    assert again["client_secret"], again
    assert len(_payments_of(stand_db, first["id"])) == 1


def test_c4_same_key_with_another_sum_is_idempotency_key_reused(api, stand_db, cleanup, case):
    """R3: 409 `idempotency_key_reused` naming the key; no row, no payment."""
    shop.top_ups_served(api)
    customer, client = _creator(api, stand_db, cleanup, case)
    key = _key(case)
    first = a.status(shop.create_top_up(client, AMOUNT, key), 201)

    with a.db_diff(stand_db, shop.TOP_UPS_OF, (customer,)):
        body = a.error(shop.create_top_up(client, "25.51", key), "conflict", code="idempotency_key_reused")

    assert a.field(body, "extra") == {"idempotency_key": key}, body
    assert len(_payments_of(stand_db, first["id"])) == 1


def test_c5_same_key_of_another_customer_is_another_top_up(api, stand_db, cleanup, case):
    """R4: the key is the customer's own — another customer's equal key makes a separate top-up and payment."""
    shop.top_ups_served(api)
    first_customer, first_client = _creator(api, stand_db, cleanup, case, "a")
    second_customer, second_client = _creator(api, stand_db, cleanup, case, "b")
    key = _key(case, "shared")

    first = a.status(shop.create_top_up(first_client, AMOUNT, key), 201)
    second = a.status(shop.create_top_up(second_client, AMOUNT, key), 201)

    assert first["id"] != second["id"]
    assert first["payment_id"] != second["payment_id"]
    for customer, made in ((first_customer, first), (second_customer, second)):
        (row,) = stand_db.all(shop.TOP_UPS_OF, (customer,))
        assert (str(row["id"]), row["idempotency_key"], row["status"]) == (made["id"], key, "pending"), row
        assert len(_payments_of(stand_db, made["id"])) == 1


# ---------------------------------------------------------------- R5: the limits


@pytest.mark.parametrize("amount", ["0.99", "10000.01"], ids=["below_min", "above_max"])
def test_c6_sum_outside_the_limits_is_refused_and_nothing_made(api, stand_db, cleanup, case, amount):
    """R5 (D-0032): 422 `top_up_amount_out_of_range` with the sum and both limits; no row, no payment of that sum."""
    shop.top_ups_served(api)
    customer, client = _creator(api, stand_db, cleanup, case)
    since = stand_db.scalar("SELECT now()")

    with (
        a.db_diff(stand_db, shop.TOP_UPS_OF, (customer,)),
        a.db_diff(
            stand_db,
            "SELECT id FROM paymock.payments WHERE amount = %s AND created_at >= %s",
            (Decimal(amount), since),
        ),
    ):
        body = a.error(shop.create_top_up(client, amount, _key(case)), "business", code="top_up_amount_out_of_range")

    assert a.field(body, "extra") == {"amount": amount, "min": shop.TOP_UP_MIN, "max": shop.TOP_UP_MAX}, body


# ---------------------------------------------------------------- R6: the request's form


def _bad_requests(key: str) -> list[Any]:
    good = {"Idempotency-Key": key}
    return [
        pytest.param({"json": {"amount": AMOUNT}}, id="no_key"),
        pytest.param({"json": {"amount": AMOUNT}, "headers": {"Idempotency-Key": "two words"}}, id="key_with_space"),
        pytest.param({"json": {"amount": AMOUNT}, "headers": {"Idempotency-Key": "k" * 256}}, id="key_too_long"),
        pytest.param({"json": {"amount": 25.5}, "headers": good}, id="amount_json_number"),
        pytest.param({"json": {"amount": "25.555"}, "headers": good}, id="amount_three_decimals"),
        pytest.param({"json": {"amount": AMOUNT, "currency": "USD"}, "headers": good}, id="extra_field"),
        pytest.param({"json": {}, "headers": good}, id="no_amount"),
    ]


@pytest.mark.parametrize("request_kwargs", _bad_requests("qa-r6-key"))
def test_c7_malformed_request_is_validation_failed_and_nothing_made(api, stand_db, cleanup, case, request_kwargs):
    """R6: no key, a key outside `^[\\x21-\\x7e]{1,255}$`, a JSON number or a third decimal for the sum, an unknown or a
    missing field — 422 `validation_failed`, no row."""
    shop.top_ups_served(api)
    customer, client = _creator(api, stand_db, cleanup, case)

    with a.db_diff(stand_db, shop.TOP_UPS_OF, (customer,)):
        body = a.error(client.post(shop.TOP_UPS, **request_kwargs), "validation")

    assert "id" not in body, body


# ---------------------------------------------------------------- R7: who may call


ENDPOINTS = [
    pytest.param("POST", shop.TOP_UPS, id="create"),
    pytest.param("GET", shop.TOP_UPS, id="list"),
    pytest.param("GET", shop.top_up_path(uuid.UUID(int=1)), id="status"),
]


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
@pytest.mark.parametrize(
    ("caller", "code"),
    [pytest.param("anonymous", "token_missing", id="no_token"), pytest.param("garbage", "token_invalid", id="garbage")],
)
def test_c8_top_ups_need_the_customers_token(api, method, path, caller, code):
    """R7: without a token — 401 `token_missing`, with a garbage one — 401 `token_invalid`; never a top-up."""
    shop.top_ups_served(api)
    client = api.anonymous() if caller == "anonymous" else api.garbage()
    kwargs = {"json": {"amount": AMOUNT}, "headers": {"Idempotency-Key": "qa-r7-key"}} if method == "POST" else {}

    body = a.error(client.request(method, path, **kwargs), "unauthorized", code=code)

    assert "id" not in body, body


# ---------------------------------------------------------------- R8: the status


def test_c9_owner_reads_the_top_up_without_payment_details(api, stand_db, cleanup, case):
    """R8 (D-0031): 200 `TopUpOut` — the created top-up without `client_secret` and `payment_id`."""
    shop.top_ups_served(api)
    _, client = _creator(api, stand_db, cleanup, case)
    created = a.status(shop.create_top_up(client, AMOUNT, _key(case)), 201)

    body = a.status(client.get(shop.top_up_path(created["id"])), 200)

    assert set(body) == shop.TOP_UP_FIELDS, f"TopUpOut fields: {body!r}"
    for name in ("id", "amount", "currency", "created_at"):
        assert body[name] == created[name], f"{name}: {body[name]!r} != {created[name]!r}"
    stored = stand_db.one(shop.TOP_UP_ROW, (uuid.UUID(created["id"]),))
    assert body["status"] == stored["status"], (body, stored)


@pytest.mark.parametrize("whose", ["foreign", "unknown"])
def test_c10_foreign_or_unknown_top_up_is_not_found(api, stand_db, cleanup, case, whose):
    """R8: another customer's top-up and an id nobody has read the same — 404 `top_up_not_found` naming the id."""
    shop.top_ups_served(api)
    _, owner = _creator(api, stand_db, cleanup, case, "owner")
    _, stranger = _creator(api, stand_db, cleanup, case, "stranger")
    if whose == "foreign":
        top_up_id = a.status(shop.create_top_up(owner, AMOUNT, _key(case)), 201)["id"]
    else:
        top_up_id = str(uuid.uuid4())

    body = a.error(stranger.get(shop.top_up_path(top_up_id)), "not_found", code="top_up_not_found")

    assert a.field(body, "extra") == {"top_up_id": top_up_id}, body


# ---------------------------------------------------------------- R9: the list


def test_c11_list_is_the_owners_top_ups_newest_first(api, stand_db, cleanup, case):
    """R9 (D-0018): only the owner's top-ups, `id desc`, total is the owner's count; another customer's top-ups in the
    same table are not seen. Rows are seeded (any status), the list is read through the API."""
    shop.top_ups_served(api)
    customer, client = _creator(api, stand_db, cleanup, case, "owner")
    other, _ = _creator(api, stand_db, cleanup, case, "other")
    mine = [
        shop.seed_top_up(stand_db, customer, "1.00", status="created", payment_id=None),
        shop.seed_top_up(stand_db, customer, "2.00", status="pending", payment_id=uuid.uuid4()),
        shop.seed_top_up(stand_db, customer, "3.00", status="failed", payment_id=uuid.uuid4()),
    ]
    shop.seed_top_up(stand_db, other, "4.00", status="pending", payment_id=uuid.uuid4())

    pages = [shop.page(client, shop.TOP_UPS, limit=2, offset=offset) for offset in (0, 2, 4)]

    assert [p["total"] for p in pages] == [3, 3, 3]
    listed = [item for p in pages for item in p["items"]]
    assert [item["id"] for item in listed] == [str(top_up_id) for top_up_id in sorted(mine, reverse=True)]
    for item in listed:
        assert set(item) == shop.TOP_UP_FIELDS, f"TopUpOut fields: {item!r}"
    assert [(item["amount"], item["status"]) for item in listed] == [
        ("3.00", "failed"),
        ("2.00", "pending"),
        ("1.00", "created"),
    ]


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"limit": 0}, id="limit_zero"),
        pytest.param({"limit": 101}, id="limit_over_100"),
        pytest.param({"offset": -1}, id="offset_negative"),
        pytest.param({"offset": shop.MAX_OFFSET + 1}, id="offset_past_int32"),
    ],
)
def test_c12_list_window_outside_the_bounds_is_validation_failed(api, params):
    """R9: limit 1..100, offset 0..2147483647, as every list of the project — outside is `validation_failed`."""
    shop.top_ups_served(api)

    body = a.error(shop.as_customer(api, shop.ANNA).get(shop.TOP_UPS, params=params), "validation")

    assert "items" not in body, body


def test_c13_list_without_parameters_is_the_first_page_of_twenty(api, stand_db, cleanup, case):
    """R9 (D-0018): no parameters — {items, total, limit: 20, offset: 0}; a customer without top-ups gets an empty
    page."""
    shop.top_ups_served(api)
    _, client = _creator(api, stand_db, cleanup, case)

    body = a.status(client.get(shop.TOP_UPS), 200)

    assert body == {"items": [], "total": 0, "limit": 20, "offset": 0}
