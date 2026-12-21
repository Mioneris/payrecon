"""Smoke: every service of the dev compose is up and reaches its database."""

import httpx
import pytest

SERVICES = ["shop", "paymock"]


@pytest.mark.parametrize("service", SERVICES)
def test_health_answers_ok(service: str, request: pytest.FixtureRequest) -> None:
    client: httpx.Client = request.getfixturevalue(service)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("service", SERVICES)
def test_ready_reports_no_failed_checks(service: str, request: pytest.FixtureRequest) -> None:
    client: httpx.Client = request.getfixturevalue(service)

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "failed": []}
