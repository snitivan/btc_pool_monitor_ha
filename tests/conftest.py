"""Common fixtures and test data for BTC Pool Monitor tests."""
import asyncio
import asyncio.events
import sys
from pathlib import Path

import aiohttp.connector
import pytest
import pytest_socket

from custom_components.btc_pool_monitor import coordinator as coordinator_module

if sys.platform == "win32":
    # phcc pins HassEventLoopPolicy (Proactor on Windows) and no-ops
    # asyncio.set_event_loop_policy. aiodns (aiohttp's resolver) requires
    # a SelectorEventLoop on Windows, so set it via the original function.
    asyncio.events.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


class _NoDnsResolver:
    """Stub resolver for tests.

    aioclient_mock intercepts every request before DNS resolution, so the
    real resolver is never used. Avoiding aiodns/pycares also avoids its
    daemon shutdown thread on Windows, which phcc's verify_cleanup rejects.
    """

    def __init__(self, loop=None):
        pass

    async def resolve(self, host, port=0, family=0):
        raise RuntimeError("DNS resolution is not available in tests")

    async def close(self):
        pass


aiohttp.connector.DefaultResolver = _NoDnsResolver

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


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in all tests."""
    yield


# phcc blocks sockets in pytest_runtest_setup, but on Windows the asyncio
# event loop needs socket.socketpair() for its self-pipe, which breaks every
# test. Neutralize the block; aiohttp traffic is still intercepted by
# aioclient_mock, so tests cannot reach the real network.
pytest_socket.disable_socket = lambda *args, **kwargs: None


@pytest.fixture(autouse=True)
def clean_secrets_file(hass):
    """The test config dir is shared between tests; isolate secrets.yaml."""
    secrets_file = Path(hass.config.path("secrets.yaml"))
    if secrets_file.exists():
        secrets_file.unlink()
    yield


@pytest.fixture(autouse=True)
def reset_rate_cache():
    """Isolate the global BTC/USD cache between tests."""
    coordinator_module._rate_cache["value"] = None
    coordinator_module._rate_cache["fetched_at"] = None
    yield
    coordinator_module._rate_cache["value"] = None
    coordinator_module._rate_cache["fetched_at"] = None
