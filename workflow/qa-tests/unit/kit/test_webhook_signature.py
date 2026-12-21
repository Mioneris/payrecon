"""Webhook signature of the kit (W20 of scratchpad-paymock-webhooks § Design «kit/webhooks.py»): one implementation for
the sender (paymock, 3.2) and the receiver (shop, 4.1).

The known vector is computed independently with `hmac` (HMAC-SHA256 of `f"{t}."` + body, hex). S1: written before
`kit.webhooks` exists, so this file is not in the red record (a missing module is a collection error, not a red).
"""

from __future__ import annotations

import hashlib
import hmac

import pytest
from kit.webhooks import WebhookSignatureError, signature_header, verify

SECRET = "whsec_unit_vector_secret"  # noqa: S105 — a test vector, not a credential
BODY = b'{"id":"evt_1","type":"payment.succeeded"}'
T = 1766318400
# hmac.new(SECRET, b"1766318400." + BODY, sha256).hexdigest(), computed outside the kit.
V1 = "95066e0c1321e372f0f6d8943bd3bd2bf068246c3df807957886c7499b84ea0a"
HEADER = f"t={T},v1={V1}"


def test_c1_header_of_the_known_vector():
    assert signature_header(SECRET, BODY, T) == HEADER
    assert hmac.new(SECRET.encode(), f"{T}.".encode() + BODY, hashlib.sha256).hexdigest() == V1


def test_c2_timestamp_is_part_of_what_is_signed():
    assert signature_header(SECRET, BODY, T + 1) != HEADER
    assert signature_header(SECRET, BODY, T + 1).startswith(f"t={T + 1},v1=")


@pytest.mark.parametrize("now", [pytest.param(T, id="same_second"), pytest.param(T + 300, id="300_later"),
                                 pytest.param(T - 300, id="300_earlier")])
def test_c3_valid_signature_within_tolerance_passes(now):
    verify(SECRET, BODY, HEADER, now=now)


def test_c4_one_matching_v1_among_several_is_enough():
    verify(SECRET, BODY, f"t={T},v1={'0' * 64},v1={V1}", now=T)


def _reason(header: str, *, body: bytes = BODY, now: int = T, secret: str = SECRET) -> str:
    with pytest.raises(WebhookSignatureError) as refused:
        verify(secret, body, header, now=now)
    return str(refused.value.reason)


@pytest.mark.parametrize("now", [pytest.param(T + 301, id="301_later"), pytest.param(T - 301, id="301_earlier")])
def test_c5_signature_older_or_newer_than_tolerance_is_expired(now):
    assert _reason(HEADER, now=now) == "expired"


def test_c6_tolerance_is_a_parameter():
    verify(SECRET, BODY, HEADER, now=T + 600, tolerance_s=600)
    with pytest.raises(WebhookSignatureError) as refused:
        verify(SECRET, BODY, HEADER, now=T + 61, tolerance_s=60)
    assert str(refused.value.reason) == "expired"


@pytest.mark.parametrize(
    ("body", "secret", "header"),
    [
        pytest.param(BODY.replace(b"evt_1", b"evt_2"), SECRET, HEADER, id="body_byte_changed"),
        pytest.param(BODY + b" ", SECRET, HEADER, id="body_extended"),
        pytest.param(BODY, SECRET + "x", HEADER, id="other_secret"),
        pytest.param(BODY, SECRET, f"t={T},v1={'0' * 64}", id="other_v1"),
    ],
)
def test_c7_signature_of_other_bytes_is_mismatch(body, secret, header):
    assert _reason(header, body=body, secret=secret) == "mismatch"


@pytest.mark.parametrize(
    "header",
    [
        pytest.param(f"t={T}", id="no_v1"),
        pytest.param(f"v1={V1}", id="no_t"),
        pytest.param(f"t=yesterday,v1={V1}", id="t_not_a_number"),
        pytest.param(f"t={T},v1=not-hex", id="v1_not_hex"),
        pytest.param("", id="empty"),
    ],
)
def test_c8_malformed_header_is_malformed(header):
    assert _reason(header) == "malformed"
