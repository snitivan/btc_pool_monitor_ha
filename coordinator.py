"""Data coordinator for BTC Pool API."""
import logging
from datetime import timedelta

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import EARN_STATS_URL, WORKER_STATS_URL

_LOGGER = logging.getLogger(__name__)


class BtcPoolCoordinator(DataUpdateCoordinator):
    """Class to manage fetching BTC Pool data."""

    def __init__(
        self,
        hass: HomeAssistant,
        access_key: str,
        puid: str,
        location: str,
        scan_interval: int = 300,
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"BTC Pool {location}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.access_key = access_key
        self.puid = puid
        self.location = location
        # ВАЖНО: используем сессию HA, а не свою!
        self._session = async_get_clientsession(hass)

    async def _async_update_data(self) -> dict:
        """Fetch data from API."""
        params = {"access_key": self.access_key, "puid": self.puid}

        try:
            # Параллельные запросы — O(1) по времени вместо O(N)
            async with (
                self._session.get(WORKER_STATS_URL, params=params) as resp1,
                self._session.get(EARN_STATS_URL, params=params) as resp2,
            ):
                if resp1.status != 200 or resp2.status != 200:
                    raise UpdateFailed(
                        f"API error: {resp1.status}/{resp2.status}"
                    )

                worker_data = await resp1.json()
                earn_data = await resp2.json()

            if "data" not in worker_data or "data" not in earn_data:
                raise UpdateFailed("Invalid API response structure")

            # Нормализация — плоский словарь, удобный для сенсоров
            return {
                "hashrate_15m": worker_data["data"]["shares_15m"],
                "hashrate_24h": worker_data["data"]["shares_1d"]["size"],
                "workers_active": worker_data["data"]["workers_active"],
                "workers_inactive": worker_data["data"]["workers_inactive"],
                "workers_dead": worker_data["data"]["workers_dead"],
                "earnings_today": earn_data["data"]["earnings_today"] / 100_000_000,
                "earnings_yesterday": earn_data["data"]["earnings_yesterday"] / 100_000_000,
                "total_paid": earn_data["data"]["total_paid"] / 100_000_000,
                "unpaid": earn_data["data"]["unpaid"] / 100_000_000,
            }
        except aiohttp.ClientError as err:
            raise UpdateFailed(f"Network error: {err}") from err
        except (KeyError, TypeError) as err:
            raise UpdateFailed(f"Parse error: {err}") from err

    async def async_close(self) -> None:
        """Close resources (сессию HA закрывать не нужно — она общая)."""
        pass