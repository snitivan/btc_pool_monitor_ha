"""Tests for the config, options and reauth flows."""
from pathlib import Path

import aiohttp
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.data_entry_flow import FlowResultType

from custom_components.btc_pool_monitor.const import (
    CONF_ACCESS_KEY,
    CONF_FETCH_RATE,
    CONF_LOCATION_NAME,
    CONF_PUID,
    CONF_SCAN_INTERVAL,
    CONF_USD_RUB_SENSOR,
    COINGECKO_URL,
    DOMAIN,
    EARN_STATS_URL,
    WORKER_STATS_URL,
)

from .conftest import EARN_PAYLOAD, RATE_PAYLOAD, WORKER_PAYLOAD

USER_INPUT = {
    CONF_LOCATION_NAME: "Test",
    CONF_PUID: "718864",
    CONF_ACCESS_KEY: "test-key",
    CONF_SCAN_INTERVAL: 300,
    CONF_FETCH_RATE: True,
}


def _mock_api(aioclient_mock):
    aioclient_mock.get(WORKER_STATS_URL, json=WORKER_PAYLOAD)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    aioclient_mock.get(COINGECKO_URL, json=RATE_PAYLOAD)


async def test_user_flow_creates_entry_and_stores_secret(hass, aioclient_mock):
    """Full user flow: entry created, key stored in secrets.yaml only."""
    _mock_api(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "BTC Pool: Test"
    assert CONF_ACCESS_KEY not in result["data"]

    content = Path(hass.config.path("secrets.yaml")).read_text(encoding="utf-8")
    assert "btc_pool_monitor_718864: 'test-key'" in content


async def test_user_flow_invalid_auth(hass, aioclient_mock):
    """403 from the API shows invalid_auth on the form."""
    aioclient_mock.get(WORKER_STATS_URL, status=403)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass, aioclient_mock):
    """Network error shows cannot_connect on the form."""
    aioclient_mock.get(WORKER_STATS_URL, exc=aiohttp.ClientError)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_duplicate_aborts(hass, aioclient_mock):
    """Same PUID twice aborts with already_configured."""
    _mock_api(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="718864",
        version=2,
        data={CONF_PUID: "718864", CONF_LOCATION_NAME: "Test"},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow(hass, aioclient_mock):
    """Regression: options dialog opens and saves (missing-import NameError)."""
    _mock_api(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="718864",
        version=2,
        data={
            CONF_PUID: "718864",
            CONF_LOCATION_NAME: "Test",
            CONF_ACCESS_KEY: "test-key",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_SCAN_INTERVAL: 120,
            CONF_USD_RUB_SENSOR: "sensor.custom_rate",
            CONF_FETCH_RATE: False,
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SCAN_INTERVAL] == 120
    assert entry.options[CONF_USD_RUB_SENSOR] == "sensor.custom_rate"
    assert entry.options[CONF_FETCH_RATE] is False


async def test_reauth_flow(hass, aioclient_mock):
    """Reauth replaces the key in secrets and keeps it out of entry.data."""
    _mock_api(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="718864",
        version=2,
        data={
            CONF_PUID: "718864",
            CONF_LOCATION_NAME: "Test",
            CONF_ACCESS_KEY: "old-key",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "reauth", "entry_id": entry.entry_id},
        data=entry.data,
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ACCESS_KEY: "new-key"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert CONF_ACCESS_KEY not in entry.data

    content = Path(hass.config.path("secrets.yaml")).read_text(encoding="utf-8")
    assert "btc_pool_monitor_718864: 'new-key'" in content
