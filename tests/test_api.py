"""Tests for the CloverPool API coordinator and value parsers."""
import asyncio

import pytest

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.btc_pool_monitor.const import (
    COINGECKO_URL,
    EARN_STATS_URL,
    WORKER_STATS_URL,
)
from custom_components.btc_pool_monitor.coordinator import (
    BtcPoolCoordinator,
    _clean_and_parse_float,
    _safe_float,
    _safe_int,
)

from .conftest import EARN_PAYLOAD, RATE_PAYLOAD, WORKER_PAYLOAD


def _make_coordinator(hass, **kwargs):
    return BtcPoolCoordinator(
        hass,
        access_key="test-key",
        puid="718864",
        location="Test",
        **kwargs,
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, 0.0),
        ("", 0.0),
        ("123.45", 123.45),
        ("1,234.5", 1234.5),
        (12, 12.0),
        (0.5, 0.5),
        ("abc", 0.0),
        ("-", 0.0),
        ("-5.5", -5.5),
    ],
)
def test_clean_and_parse_float(value, expected):
    """Parser handles numbers, strings with separators and garbage."""
    assert _clean_and_parse_float(value) == expected


def test_safe_int_and_safe_float():
    """Safe wrappers return defaults for missing values."""
    assert _safe_int("7") == 7
    assert _safe_int(None) == 0
    assert _safe_float(None, default=1.0) == 1.0
    assert _safe_float("") == 0.0
    assert _safe_float("2.5") == 2.5


async def test_update_data(hass, aioclient_mock):
    """Happy path: both endpoints plus CoinGecko are parsed correctly."""
    aioclient_mock.get(WORKER_STATS_URL, json=WORKER_PAYLOAD)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    aioclient_mock.get(COINGECKO_URL, json=RATE_PAYLOAD)
    coordinator = _make_coordinator(hass)
    try:
        data = await coordinator._async_update_data()
    finally:
        await coordinator.async_shutdown_safe()

    assert data["hashrate_15m"] == 120.5
    assert data["hashrate_24h"] == 118.25
    assert data["workers_active"] == 3
    assert data["workers_inactive"] == 1
    assert data["workers_dead"] == 0
    assert data["earnings_today"] == pytest.approx(0.0015)
    assert data["earnings_yesterday"] == pytest.approx(0.003)
    assert data["total_paid"] == pytest.approx(5.0)
    assert data["unpaid"] == pytest.approx(0.0025)
    assert data["btc_usd_rate"] == 100000


async def test_update_data_without_rate(hass, aioclient_mock):
    """fetch_rate=False skips CoinGecko entirely."""
    aioclient_mock.get(WORKER_STATS_URL, json=WORKER_PAYLOAD)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    coordinator = _make_coordinator(hass, fetch_rate=False)
    try:
        data = await coordinator._async_update_data()
    finally:
        await coordinator.async_shutdown_safe()

    assert data["btc_usd_rate"] is None
    assert aioclient_mock.call_count == 2


async def test_update_data_auth_failed(hass, aioclient_mock):
    """401 from the pool API surfaces as ConfigEntryAuthFailed."""
    aioclient_mock.get(WORKER_STATS_URL, status=401)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    coordinator = _make_coordinator(hass)
    try:
        with pytest.raises(ConfigEntryAuthFailed):
            await coordinator._async_update_data()
    finally:
        await coordinator.async_shutdown_safe()


async def test_update_data_api_error(hass, aioclient_mock):
    """Non-200 status raises UpdateFailed."""
    aioclient_mock.get(WORKER_STATS_URL, status=500)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    coordinator = _make_coordinator(hass)
    try:
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()
    finally:
        await coordinator.async_shutdown_safe()


async def test_update_data_invalid_structure(hass, aioclient_mock):
    """Response without a 'data' key raises UpdateFailed."""
    aioclient_mock.get(WORKER_STATS_URL, json={})
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    coordinator = _make_coordinator(hass)
    try:
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()
    finally:
        await coordinator.async_shutdown_safe()


async def test_partial_failure_closes_other_response(
    hass, aioclient_mock, monkeypatch
):
    """If one request fails, the other response must still be closed."""
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMockResponse,
    )

    closed = []
    original_close = AiohttpClientMockResponse.close

    def tracking_close(self):
        closed.append(self)
        return original_close(self)

    monkeypatch.setattr(AiohttpClientMockResponse, "close", tracking_close)
    aioclient_mock.get(WORKER_STATS_URL, exc=asyncio.TimeoutError)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    coordinator = _make_coordinator(hass)
    try:
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()
    finally:
        await coordinator.async_shutdown_safe()

    assert len(closed) == 1
