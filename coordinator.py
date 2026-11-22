"""Data coordinator for CloverPool API."""
import logging
import re
from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import COINGECKO_URL, EARN_STATS_URL, WORKER_STATS_URL

_LOGGER = logging.getLogger(__name__)


def _clean_and_parse_float(value: Any) -> float:
    """Максимально надежный парсер чисел из API."""
    if value is None or value == "":
        return 0.0
    cleaned = re.sub(r'[^\d.\-]', '', str(value))
    parts = cleaned.split('.')
    if len(parts) > 2:
        cleaned = parts[0] + '.' + ''.join(parts[1:])
    if not cleaned or cleaned == "-" or cleaned == ".":
        return 0.0
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(_clean_and_parse_float(value))
    except (ValueError, TypeError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    result = _clean_and_parse_float(value)
    return result if result != 0.0 else default


class BtcPoolCoordinator(DataUpdateCoordinator):
    """Class to manage fetching CloverPool data."""

    def __init__(
        self,
        hass: HomeAssistant,
        access_key: str,
        puid: str,
        location: str,
        scan_interval: int = 300,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"CloverPool {location}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.access_key = access_key
        self.puid = puid
        self.location = location
        self._session = async_get_clientsession(hass)

    async def _async_update_data(self) -> dict:
        """Fetch data from API."""
        params = {"access_key": self.access_key, "puid": self.puid}

        try:
            # 3 параллельных запроса: worker stats, earn stats, BTC/USD rate
            async with (
                self._session.get(WORKER_STATS_URL, params=params) as resp1,
                self._session.get(EARN_STATS_URL, params=params) as resp2,
                self._session.get(COINGECKO_URL, params={"ids": "bitcoin", "vs_currencies": "usd"}) as resp3,
            ):
                if resp1.status != 200 or resp2.status != 200:
                    raise UpdateFailed(f"CloverPool API error: {resp1.status}/{resp2.status}")
                if resp3.status != 200:
                    _LOGGER.warning("CoinGecko API error: %s", resp3.status)
                    btc_usd_rate = 0.0
                else:
                    coingecko_data = await resp3.json()
                    btc_usd_rate = _safe_float(coingecko_data.get("bitcoin", {}).get("usd"))

                worker_data = await resp1.json()
                earn_data = await resp2.json()

            if "data" not in worker_data or "data" not in earn_data:
                raise UpdateFailed("Invalid CloverPool API response structure")

            worker = worker_data["data"]
            earn = earn_data["data"]

            # Адаптивный парсинг хешрейта
            raw_24h = worker.get("shares_1d")
            if isinstance(raw_24h, dict):
                hashrate_24h = _safe_float(raw_24h.get("size"))
            else:
                hashrate_24h = _safe_float(raw_24h)

            return {
                # Базовые данные майнинга
                "hashrate_15m": _safe_float(worker.get("shares_15m")),
                "hashrate_24h": hashrate_24h,
                "workers_active": _safe_int(worker.get("workers_active")),
                "workers_inactive": _safe_int(worker.get("workers_inactive")),
                "workers_dead": _safe_int(worker.get("workers_dead")),
                "earnings_today": _clean_and_parse_float(earn.get("earnings_today")) / 100_000_000,
                "earnings_yesterday": _clean_and_parse_float(earn.get("earnings_yesterday")) / 100_000_000,
                "total_paid": _clean_and_parse_float(earn.get("total_paid")) / 100_000_000,
                "unpaid": _clean_and_parse_float(earn.get("unpaid")) / 100_000_000,
                # Курс BTC/USD (для финансовых сенсоров)
                "btc_usd_rate": btc_usd_rate,
            }
            
        except aiohttp.ClientError as err:
            raise UpdateFailed(f"Network error: {err}") from err
        except Exception as err:
            raise UpdateFailed(f"Unexpected error: {err}") from err

    async def async_close(self) -> None:
        pass