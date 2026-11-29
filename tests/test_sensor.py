"""Tests for sensor entity attributes."""
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.btc_pool_monitor.const import (
    CONF_ACCESS_KEY,
    CONF_LOCATION_NAME,
    CONF_PUID,
    DOMAIN,
    EARN_STATS_URL,
    WORKER_STATS_URL,
    COINGECKO_URL,
)

from .conftest import EARN_PAYLOAD, RATE_PAYLOAD, WORKER_PAYLOAD


async def test_worker_sensors_keep_pcs_unit(hass, aioclient_mock):
    """Worker counts must keep the legacy 'pcs' unit for statistics history."""
    aioclient_mock.get(WORKER_STATS_URL, json=WORKER_PAYLOAD)
    aioclient_mock.get(EARN_STATS_URL, json=EARN_PAYLOAD)
    aioclient_mock.get(COINGECKO_URL, json=RATE_PAYLOAD)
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

    for slug, expected in (
        ("active_workers", "3"),
        ("inactive_workers", "1"),
        ("dead_workers", "0"),
    ):
        state = hass.states.get(f"sensor.btc_pool_test_{slug}")
        assert state is not None, slug
        assert state.state == expected
        assert state.attributes.get("unit_of_measurement") == "pcs", slug