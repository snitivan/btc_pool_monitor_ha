"""Data coordinator for CloverPool API."""
import asyncio
import logging
import re
from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import COINGECKO_URL, DOMAIN, EARN_STATS_URL, WORKER_STATS_URL

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=15)
SATOSHI_PER_BTC = 100_000_000


def _clean_and_parse_float(value: Any) -> float:
    """Максимально надежный парсер чисел из API."""
    if value is None or value == "":
        return 0.0
    # Если пришла уже числовая значение — используем напрямую
    if isinstance(value, (int, float)):
        return float(value)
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
    """Парсит float; возвращает default только если значение отсутствует/пустое."""
    if value is None or value == "":
        return default
    return _clean_and_parse_float(value)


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

    @property
    def device_info(self) -> DeviceInfo:
        """Единое устройство для всех сенсоров этой локации/пула."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.puid)},
            name=f"BTC Pool: {self.location}",
            manufacturer="CloverPool",
            model="Mining Pool",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def _async_update_data(self) -> dict:
        """Fetch data from API."""
        params = {"access_key": self.access_key, "puid": self.puid}

        try:
            # 3 параллельных запроса: worker stats, earn stats, BTC/USD rate
            async with asyncio.timeout(REQUEST_TIMEOUT.total):
                resp1, resp2, resp3 = await asyncio.gather(
                    self._session.get(WORKER_STATS_URL, params=params),
                    self._session.get(EARN_STATS_URL, params=params),
                    self._session.get(
                        COINGECKO_URL,
                        params={"ids": "bitcoin", "vs_currencies": "usd"},
                    ),
                )

            if resp1.status != 200 or resp2.status != 200:
                raise UpdateFailed(
                    f"CloverPool API error: {resp1.status}/{resp2.status}"
                )

            if resp3.status != 200:
                _LOGGER.warning("CoinGecko API error: %s", resp3.status)
                btc_usd_rate = 0.0
            else:
                try:
                    coingecko_data = await resp3.json()
                    btc_usd_rate = _safe_float(
                        coingecko_data.get("bitcoin", {}).get("usd")
                    )
                except (aiohttp.ClientError, ValueError) as err:
                    _LOGGER.warning("CoinGecko response parse error: %s", err)
                    btc_usd_rate = 0.0

            try:
                worker_data = await resp1.json()
                earn_data = await resp2.json()
            finally:
                resp1.close()
                resp2.close()
                resp3.close()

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
                "earnings_today": _clean_and_parse_float(earn.get("earnings_today")) / SATOSHI_PER_BTC,
                "earnings_yesterday": _clean_and_parse_float(earn.get("earnings_yesterday")) / SATOSHI_PER_BTC,
                "total_paid": _clean_and_parse_float(earn.get("total_paid")) / SATOSHI_PER_BTC,
                "unpaid": _clean_and_parse_float(earn.get("unpaid")) / SATOSHI_PER_BTC,
                # Курс BTC/USD (для финансовых сенсоров)
                "btc_usd_rate": btc_usd_rate,
            }

        except asyncio.TimeoutError as err:
            raise UpdateFailed("Request timed out") from err
        except aiohttp.ClientError as err:
            raise UpdateFailed(f"Network error: {err}") from err
        except UpdateFailed:
            raise
        except Exception as err:
            raise UpdateFailed(f"Unexpected error: {err}") from err

    async def async_close(self) -> None:
        """Ничего не закрываем — сессия общая (clientsession), её не владеем мы."""
        return None