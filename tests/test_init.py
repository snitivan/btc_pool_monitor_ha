"""Tests for setup, unload, secret resolution and migration."""
from pathlib import Path

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState

from custom_components.btc_pool_monitor.const import (
    CONF_ACCESS_KEY,
    CONF_FETCH_RATE,
    CONF_LOCATION_NAME,
    CONF_PUID,
    DOMAIN,
    EARN_STATS_URL,
    WORKER_STATS_URL,
    COINGECKO_URL,
)

from .conftest import EARN_PAYLOAD, RATE_PAYLOAD, WORKER_PAYLOAD


def _mock_api(aioclient_mock):
    aioclient_mock.get(WORKER_STATS_URL, json=WORKER_PAYLOAD)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    aioclient_mock.get(COINGECKO_URL, json=RATE_PAYLOAD)


def _entry_data(**overrides):
    data = {CONF_PUID: "718864", CONF_LOCATION_NAME: "Test"}
    data.update(overrides)
    return data


async def test_setup_and_unload(hass, aioclient_mock):
    """Entry sets up sensors and unloads cleanly."""
    _mock_api(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="718864",
        version=2,
        data=_entry_data(**{CONF_ACCESS_KEY: "test-key"}),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    state = hass.states.get("sensor.btc_pool_test_hashrate_15m")
    assert state is not None
    assert state.state == "120.5"
    # Финансовый сенсор: 0.0015 BTC * 100000 USD
    usd = hass.states.get("sensor.btc_pool_test_earnings_today_usd")
    assert usd is not None
    assert usd.state == "150.0"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_rub_sensor_uses_external_rate(hass, aioclient_mock):
    """RUB conversion follows the external USD/RUB sensor."""
    _mock_api(aioclient_mock)
    hass.states.async_set("sensor.cbr_usd_rate", "90.0")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="718864",
        version=2,
        data=_entry_data(**{CONF_ACCESS_KEY: "test-key"}),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    rub = hass.states.get("sensor.btc_pool_test_earnings_today_rub")
    assert rub is not None
    assert rub.state == "13500.0"


async def test_access_key_from_secrets(hass, aioclient_mock):
    """Key is resolved from secrets.yaml when absent from entry.data."""
    _mock_api(aioclient_mock)
    Path(hass.config.path("secrets.yaml")).write_text(
        "btc_pool_monitor_718864: 'secret-key'\n", encoding="utf-8"
    )
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="718864", version=2, data=_entry_data()
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN][entry.entry_id]
    assert coordinator.access_key == "secret-key"


async def test_missing_key_triggers_reauth(hass, aioclient_mock):
    """No key anywhere -> setup error and a reauth flow."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="718864", version=2, data=_entry_data()
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR

    flows = hass.config_entries.flow.async_progress()
    assert len(flows) == 1
    assert flows[0]["context"]["source"] == "reauth"


async def test_migration_v1_to_v2(hass, aioclient_mock):
    """v1 entry: key moves to secrets.yaml, version bumps to 2.1."""
    _mock_api(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="718864",
        version=1,
        minor_version=0,
        data=_entry_data(**{CONF_ACCESS_KEY: "legacy-key"}),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.version == 2
    assert entry.minor_version == 1
    assert CONF_ACCESS_KEY not in entry.data
    assert entry.state is ConfigEntryState.LOADED
    content = Path(hass.config.path("secrets.yaml")).read_text(encoding="utf-8")
    assert "btc_pool_monitor_718864: 'legacy-key'" in content


async def test_fetch_rate_disabled_skips_financial_sensors(hass, aioclient_mock):
    """fetch_rate=False removes the rate sensor and USD/RUB sensors."""
    aioclient_mock.get(WORKER_STATS_URL, json=WORKER_PAYLOAD)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="718864",
        version=2,
        data=_entry_data(**{CONF_ACCESS_KEY: "test-key", CONF_FETCH_RATE: False}),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.btc_pool_test_hashrate_15m") is not None
    assert hass.states.get("sensor.btc_pool_test_btc_usd_rate") is None
    assert hass.states.get("sensor.btc_pool_test_earnings_today_usd") is None
    assert hass.states.get("sensor.btc_pool_test_unpaid_rub") is None
