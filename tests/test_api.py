"""Тесты парсеров значений, координатора CloverPool API и кеша курса BTC/USD."""

import asyncio
from datetime import datetime, timedelta, timezone

import aiohttp
import pytest

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.btc_pool_monitor import coordinator as coordinator_module
from custom_components.btc_pool_monitor.const import (
    COINGECKO_CACHE_TTL,
    COINGECKO_URL,
    EARN_STATS_URL,
    WORKER_STATS_URL,
)
from custom_components.btc_pool_monitor.coordinator import (
    BtcPoolCoordinator,
    _async_get_btc_usd_rate,
    _clean_and_parse_float,
    _rate_cache_is_fresh,
    _safe_float,
    _safe_int,
)

WORKER_PAYLOAD = {
    "data": {
        "shares_15m": "120.5",
        "shares_1d": {"size": "118.25"},
        "workers_active": "3",
        "workers_inactive": "1",
        "workers_dead": "0",
    }
}
EARN_PAYLOAD = {
    "data": {
        "earnings_today": "150000",
        "earnings_yesterday": "300000",
        "total_paid": "500000000",
        "unpaid": "250000",
    }
}
RATE_PAYLOAD = {"bitcoin": {"usd": 100000}}


class FakeResponse:
    """Ответ API без сети: статус, JSON и отметка о закрытии."""

    def __init__(self, status=200, payload=None, json_error=None):
        self.status = status
        self._payload = payload
        self._json_error = json_error
        self.closed = False

    async def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._payload

    def close(self):
        self.closed = True


class FakeRequest:
    """Как aiohttp _RequestContextManager: и awaitable, и async with."""

    def __init__(self, result):
        self._result = result

    def __await__(self):
        async def _run():
            if isinstance(self._result, BaseException):
                raise self._result
            return self._result
        return _run().__await__()

    async def __aenter__(self):
        if isinstance(self._result, BaseException):
            raise self._result
        return self._result

    async def __aexit__(self, *exc):
        if not isinstance(self._result, BaseException):
            self._result.close()
        return False


class FakeSession:
    """Подменяет aiohttp-сессию: маршруты url -> ответ или исключение."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(url)
        return FakeRequest(self.routes[url])


def make_coordinator(session, fetch_rate=True):
    # Без HA harness: создаём координатор в обход __init__,
    # который требует hass и общую clientsession.
    coord = BtcPoolCoordinator.__new__(BtcPoolCoordinator)
    coord.access_key = "test-key"
    coord.puid = "718864"
    coord.location = "Test"
    coord.fetch_rate = fetch_rate
    coord._session = session
    return coord


def pool_routes(worker=None, earn=None, rate=None):
    return {
        WORKER_STATS_URL: worker if worker is not None else FakeResponse(payload=WORKER_PAYLOAD),
        EARN_STATS_URL: earn if earn is not None else FakeResponse(payload=EARN_PAYLOAD),
        COINGECKO_URL: rate if rate is not None else FakeResponse(payload=RATE_PAYLOAD),
    }


@pytest.fixture(autouse=True)
def reset_rate_cache():
    """Глобальный кеш курса изолируем между тестами."""
    coordinator_module._rate_cache["value"] = None
    coordinator_module._rate_cache["fetched_at"] = None
    yield
    coordinator_module._rate_cache["value"] = None
    coordinator_module._rate_cache["fetched_at"] = None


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
    assert _clean_and_parse_float(value) == expected


def test_safe_int_and_safe_float():
    assert _safe_int("7") == 7
    assert _safe_int(None) == 0
    assert _safe_float(None, default=1.0) == 1.0
    assert _safe_float("") == 0.0
    assert _safe_float("2.5") == 2.5


def test_update_data():
    routes = pool_routes()
    coord = make_coordinator(FakeSession(routes))
    data = asyncio.run(coord._async_update_data())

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
    # Все ответы закрыты, соединения не утекают
    assert all(resp.closed for resp in routes.values())


def test_update_data_hashrate_24h_plain_value():
    worker = FakeResponse(payload={"data": {**WORKER_PAYLOAD["data"], "shares_1d": "99.75"}})
    coord = make_coordinator(FakeSession(pool_routes(worker=worker)))
    data = asyncio.run(coord._async_update_data())
    assert data["hashrate_24h"] == 99.75


def test_update_data_without_rate():
    session = FakeSession(pool_routes())
    coord = make_coordinator(session, fetch_rate=False)
    data = asyncio.run(coord._async_update_data())

    assert data["btc_usd_rate"] is None
    assert session.calls == [WORKER_STATS_URL, EARN_STATS_URL]


@pytest.mark.parametrize("status", [401, 403])
def test_update_data_auth_failed(status):
    routes = pool_routes(worker=FakeResponse(status=status))
    coord = make_coordinator(FakeSession(routes))
    with pytest.raises(ConfigEntryAuthFailed):
        asyncio.run(coord._async_update_data())
    # Оба ответа пула закрыты; до курса дело не дошло
    assert routes[WORKER_STATS_URL].closed
    assert routes[EARN_STATS_URL].closed


def test_update_data_api_error():
    coord = make_coordinator(FakeSession(pool_routes(worker=FakeResponse(status=500))))
    with pytest.raises(UpdateFailed):
        asyncio.run(coord._async_update_data())


def test_update_data_invalid_structure():
    coord = make_coordinator(FakeSession(pool_routes(worker=FakeResponse(payload={}))))
    with pytest.raises(UpdateFailed, match="Invalid CloverPool API response structure"):
        asyncio.run(coord._async_update_data())


@pytest.mark.parametrize("endpoint", ["worker", "earn"])
def test_update_data_err_no_auth(endpoint):
    # CloverPool отдаёт HTTP 200 с err_no=10020 и пустым data при мёртвом ключе
    payload = {
        "err_no": 10020,
        "err_msg": "The watcher link has been deleted or the permission has expired.",
        "data": {},
    }
    routes = pool_routes(**{endpoint: FakeResponse(payload=payload)})
    session = FakeSession(routes)
    coord = make_coordinator(session)

    with pytest.raises(ConfigEntryAuthFailed, match="10020"):
        asyncio.run(coord._async_update_data())

    assert routes[WORKER_STATS_URL].closed
    assert routes[EARN_STATS_URL].closed
    # До курса дело не дошло
    assert session.calls == [WORKER_STATS_URL, EARN_STATS_URL]


def test_update_data_err_no_other():
    earn = FakeResponse(payload={"err_no": 2, "err_msg": "Operation failed", "data": {}})
    coord = make_coordinator(FakeSession(pool_routes(earn=earn)))
    with pytest.raises(UpdateFailed, match="CloverPool API error 2"):
        asyncio.run(coord._async_update_data())


def test_partial_failure_closes_other_response():
    earn = FakeResponse(payload=EARN_PAYLOAD)
    session = FakeSession(pool_routes(worker=asyncio.TimeoutError(), earn=earn))
    coord = make_coordinator(session)

    with pytest.raises(UpdateFailed, match="Request timed out"):
        asyncio.run(coord._async_update_data())

    assert earn.closed
    # До курса дело не дошло — только два запроса к пулу
    assert session.calls == [WORKER_STATS_URL, EARN_STATS_URL]


def test_network_error_raises_update_failed():
    coord = make_coordinator(FakeSession(pool_routes(worker=aiohttp.ClientError())))
    with pytest.raises(UpdateFailed, match="Network error"):
        asyncio.run(coord._async_update_data())


def test_rate_cache_freshness():
    now = datetime.now(timezone.utc)
    assert not _rate_cache_is_fresh(now)

    coordinator_module._rate_cache["value"] = 100000
    coordinator_module._rate_cache["fetched_at"] = now - timedelta(seconds=COINGECKO_CACHE_TTL - 1)
    assert _rate_cache_is_fresh(now)

    coordinator_module._rate_cache["fetched_at"] = now - timedelta(seconds=COINGECKO_CACHE_TTL)
    assert not _rate_cache_is_fresh(now)


def test_rate_fetch_updates_cache_and_reuses_it():
    session = FakeSession(pool_routes())
    now = datetime.now(timezone.utc)

    assert asyncio.run(_async_get_btc_usd_rate(session, now)) == 100000
    assert coordinator_module._rate_cache["value"] == 100000
    assert coordinator_module._rate_cache["fetched_at"] == now

    # Второй вызов в пределах TTL не делает новый запрос
    assert asyncio.run(_async_get_btc_usd_rate(session, now + timedelta(seconds=60))) == 100000
    assert session.calls == [COINGECKO_URL]


@pytest.mark.parametrize(
    "route",
    [
        FakeResponse(status=429),
        FakeResponse(status=500),
        FakeResponse(json_error=ValueError("bad json")),
        aiohttp.ClientError(),
    ],
)
def test_rate_failure_keeps_cached_value(route):
    now = datetime.now(timezone.utc)
    coordinator_module._rate_cache["value"] = 90000
    coordinator_module._rate_cache["fetched_at"] = now - timedelta(seconds=COINGECKO_CACHE_TTL * 2)

    session = FakeSession(pool_routes(rate=route))
    assert asyncio.run(_async_get_btc_usd_rate(session, now)) == 90000
    assert coordinator_module._rate_cache["value"] == 90000


def test_rate_zero_is_not_cached():
    session = FakeSession(pool_routes(rate=FakeResponse(payload={"bitcoin": {"usd": 0}})))
    now = datetime.now(timezone.utc)
    assert asyncio.run(_async_get_btc_usd_rate(session, now)) is None
    assert coordinator_module._rate_cache["fetched_at"] is None
