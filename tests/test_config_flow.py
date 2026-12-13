"""Тесты схемы формы и проверки учётных данных CloverPool."""

import asyncio
from types import SimpleNamespace

import aiohttp
import pytest
import voluptuous as vol

from custom_components.btc_pool_monitor import config_flow as config_flow_module
from custom_components.btc_pool_monitor.config_flow import (
    STEP_USER_DATA_SCHEMA,
    BtcPoolMonitorConfigFlow,
    CannotConnect,
    InvalidAuth,
    validate_api_credentials,
)
from custom_components.btc_pool_monitor.const import (
    CONF_ACCESS_KEY,
    CONF_FETCH_RATE,
    CONF_LOCATION_NAME,
    CONF_PUID,
    CONF_SCAN_INTERVAL,
)

USER_INPUT = {
    CONF_LOCATION_NAME: "Test",
    CONF_PUID: "718864",
    CONF_ACCESS_KEY: "test-key",
    CONF_SCAN_INTERVAL: 300,
    CONF_FETCH_RATE: True,
}


class FakeResponse:
    """Ответ для async with session.get(...): статус и JSON."""

    def __init__(self, status=200, payload=None, json_error=None):
        self.status = status
        self._payload = payload
        self._json_error = json_error

    async def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, result):
        self._result = result

    def get(self, url, params=None, timeout=None):
        if isinstance(self._result, BaseException):
            raise self._result
        return self._result


def run_validate(monkeypatch, result):
    session = FakeSession(result)
    monkeypatch.setattr(config_flow_module, "async_get_clientsession", lambda hass: session)
    return asyncio.run(validate_api_credentials(SimpleNamespace(), USER_INPUT))


def test_schema_accepts_valid_input():
    assert STEP_USER_DATA_SCHEMA(USER_INPUT) == USER_INPUT


def test_schema_defaults():
    data = STEP_USER_DATA_SCHEMA({
        CONF_LOCATION_NAME: "Test",
        CONF_PUID: "718864",
        CONF_ACCESS_KEY: "test-key",
    })
    assert data[CONF_SCAN_INTERVAL] == 300
    assert data[CONF_FETCH_RATE] is True


@pytest.mark.parametrize("interval", [59, 3601, "abc"])
def test_schema_rejects_bad_interval(interval):
    with pytest.raises(vol.Invalid):
        STEP_USER_DATA_SCHEMA({**USER_INPUT, CONF_SCAN_INTERVAL: interval})


@pytest.mark.parametrize("interval", [60, 3600])
def test_schema_accepts_interval_bounds(interval):
    data = STEP_USER_DATA_SCHEMA({**USER_INPUT, CONF_SCAN_INTERVAL: interval})
    assert data[CONF_SCAN_INTERVAL] == interval


def test_validate_ok_returns_title(monkeypatch):
    result = run_validate(monkeypatch, FakeResponse(payload={"data": {}}))
    assert result == {"title": "BTC Pool: Test"}


@pytest.mark.parametrize("status", [401, 403])
def test_validate_invalid_auth(monkeypatch, status):
    with pytest.raises(InvalidAuth):
        run_validate(monkeypatch, FakeResponse(status=status))


def test_validate_api_error(monkeypatch):
    with pytest.raises(CannotConnect):
        run_validate(monkeypatch, FakeResponse(status=500))


def test_validate_err_no_auth(monkeypatch):
    payload = {
        "err_no": 10020,
        "err_msg": "The watcher link has been deleted or the permission has expired.",
        "data": {},
    }
    with pytest.raises(InvalidAuth):
        run_validate(monkeypatch, FakeResponse(payload=payload))


def test_validate_err_no_other(monkeypatch):
    with pytest.raises(CannotConnect):
        run_validate(monkeypatch, FakeResponse(payload={"err_no": 2, "data": {}}))


def test_validate_missing_data_key(monkeypatch):
    with pytest.raises(InvalidAuth):
        run_validate(monkeypatch, FakeResponse(payload={}))


def test_validate_bad_json(monkeypatch):
    with pytest.raises(CannotConnect):
        run_validate(monkeypatch, FakeResponse(json_error=ValueError("bad json")))


def test_validate_network_error(monkeypatch):
    with pytest.raises(CannotConnect):
        run_validate(monkeypatch, aiohttp.ClientError())


def test_validate_timeout(monkeypatch):
    with pytest.raises(CannotConnect):
        run_validate(monkeypatch, TimeoutError())


def test_secret_name_uses_unique_id():
    entry = SimpleNamespace(unique_id="718864", entry_id="entry-1")
    assert BtcPoolMonitorConfigFlow._secret_name(entry) == "btc_pool_monitor_718864"


def test_secret_name_falls_back_to_entry_id():
    entry = SimpleNamespace(unique_id=None, entry_id="entry-1")
    assert BtcPoolMonitorConfigFlow._secret_name(entry) == "btc_pool_monitor_entry-1"
