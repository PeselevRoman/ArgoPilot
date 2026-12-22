"""Tests for the lines the plain suites never reach: an unmapped HTTP status, the real
clock, a provider date that is not text, and the forecast cases where the cache cannot
cover the request. No real network: the provider is always a fake."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from forecast import ForecastUnavailable
from main import _utc_now
from provider import ProviderError, parse_response
from tests.fakes import valid_payload
from tests.test_forecast import TODAY, build
from tests.test_unhandled_errors import make_app

pytestmark = pytest.mark.anyio


def test_unmapped_http_status_keeps_fastapi_default_body():
    client = TestClient(make_app())

    response = client.get("/http/418")

    # 418 is not a status the spec uses, so it is not wrapped as problem+json.
    assert response.status_code == 418
    assert response.json() == {"detail": "Specific"}
    assert response.headers["content-type"].startswith("application/json")


def test_utc_now_is_the_current_time_in_utc():
    before = datetime.now(UTC)

    now = _utc_now()

    assert now.tzinfo is UTC
    assert before <= now <= datetime.now(UTC)


def test_provider_date_that_is_not_text_is_refused():
    payload = valid_payload(TODAY)
    payload["daily"]["time"][2] = 20261114  # a number, not an ISO date string

    with pytest.raises(ProviderError, match="not a string"):
        parse_response(payload)


async def test_fresh_entry_too_short_for_the_request_is_refetched_then_unavailable():
    service, fake, clock = build(valid_payload(TODAY))
    await service.get(31.25, 34.79, 7)
    clock.advance(hours=1)  # still fresh, but it holds only 9 days, not 10

    with pytest.raises(ForecastUnavailable):
        await service.get(31.25, 34.79, 10)

    assert len(fake.calls) == 2  # the cache could not cover it, so the provider was asked again


async def test_fetch_too_short_with_no_previous_entry_is_unavailable():
    service, fake, _ = build(valid_payload(TODAY))

    with pytest.raises(ForecastUnavailable):
        await service.get(31.25, 34.79, 10)

    assert len(fake.calls) == 1


async def test_forget_keeps_a_newer_task_for_the_same_cell():
    service, _, _ = build(valid_payload(TODAY))
    cell = (312, 347)
    older, newer = object(), object()
    service._inflight[cell] = newer  # a newer fetch replaced the one that just ended

    service._forget(cell, older)

    assert service._inflight[cell] is newer
