"""Details of the kit's webhook signature the S1 file left open (scratchpad-paymock-webhooks § Design «kit/webhooks.py»;
S3 code pass): the refusal reads as its reason; a `v1` entry that is not hex is malformed even beside a matching one.

S3: written after the code, killing the survivors of `make mutate` over `kit/webhooks.py`.
"""

from __future__ import annotations

import pytest

from kit.webhooks import WebhookSignatureError, signature_header, verify

SECRET = "whsec_unit_vector_secret"  # noqa: S105 — a test vector, not a credential
BODY = b'{"id":"evt_1","type":"payment.succeeded"}'
T = 1766318400


def test_c1_refusal_reads_as_its_reason():
    with pytest.raises(WebhookSignatureError) as refused:
        verify(SECRET, BODY, signature_header(SECRET, BODY, T), now=T + 301)

    assert str(refused.value) == "webhook signature expired"


def test_c2_v1_with_an_equals_sign_is_malformed_even_beside_a_matching_one():
    """Each `key=value` splits at its first `=`: `v1=ab=cd` is a v1 whose value is not hex, not some other key."""
    header = f"{signature_header(SECRET, BODY, T)},v1=ab=cd"

    with pytest.raises(WebhookSignatureError) as refused:
        verify(SECRET, BODY, header, now=T)

    assert refused.value.reason == "malformed"
