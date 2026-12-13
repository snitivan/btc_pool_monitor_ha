"""Data coordinator for CloverPool API."""
import asyncio
import inspect
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    AUTH_ERR_NOS,
    COINGECKO_CACHE_TTL,
    COINGECKO_URL,
    DOMAIN,
    EARN_STATS_URL,
    WORKER_STATS_URL,
)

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


# ---------------------------------------------------------------------------
# Global BTC/USD rate cache (shared across all config entries).
# CoinGecko free tier allows ~10-30 req/min; with several entries polling
# every 60s we would blow the limit fast. One cached value per HA process,
# refreshed at most once per COINGECKO_CACHE_TTL seconds, is enough because
# the BTC rate barely moves in that window.
# ---------------------------------------------------------------------------
_rate_cache: dict[str, Any] = {"value": None, "fetched_at": None}


def _rate_cache_is_fresh(now: datetime) -> bool:
    fetched_at = _rate_cache["fetched_at"]
    if fetched_at is None or _rate_cache["value"] is None:
        return False
    return (now - fetched_at).total_seconds() < COINGECKO_CACHE_TTL


async def _async_get_btc_usd_rate(
    session: aiohttp.ClientSession, now: datetime
) -> float | None:
    """Return BTC/USD from cache, refreshing it only when stale."""
    if _rate_cache_is_fresh(now):
        return _rate_cache["value"]

    try:
        async with session.get(
            COINGECKO_URL,
            params={"ids": "bitcoin", "vs_currencies": "usd"},
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status == 429:
                _LOGGER.warning("CoinGecko rate limited (429); keeping cached value")
                return _rate_cache["value"]
            if resp.status != 200:
                _LOGGER.warning("CoinGecko API error: %s", resp.status)
                return _rate_cache["value"]
            try:
                data = await resp.json()
            except (ValueError, aiohttp.ClientError) as err:
                _LOGGER.warning("CoinGecko response parse error: %s", err)
                return _rate_cache["value"]
    except (TimeoutError, aiohttp.ClientError) as err:
        _LOGGER.warning("CoinGecko request failed: %s", err)
        return _rate_cache["value"]

    rate = _safe_float(data.get("bitcoin", {}).get("usd"), default=0.0)
    if rate > 0:
        _rate_cache["value"] = rate
        _rate_cache["fetched_at"] = now
    return _rate_cache["value"]


class BtcPoolCoordinator(DataUpdateCoordinator):
    """Class to manage fetching CloverPool data."""

    def __init__(
        self,
        hass: HomeAssistant,
        access_key: str,
        puid: str,
        location: str,
        scan_interval: int = 300,
        fetch_rate: bool = True,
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
        self.fetch_rate = fetch_rate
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
            # Параллельно: статистика майнера + выплаты.
            # Курс BTC/USD берётся из глобального кеша (см. _rate_cache),
            # чтобы не превышать лимиты CoinGecko free tier.
            async with asyncio.timeout(REQUEST_TIMEOUT.total):
                results = await asyncio.gather(
                    self._session.get(WORKER_STATS_URL, params=params),
                    self._session.get(EARN_STATS_URL, params=params),
                    return_exceptions=True,
                )

            # Закрываем все полученные ответы, даже если один из запросов
            # упал, иначе соединение утекает ("Unclosed response").
            responses = [r for r in results if not isinstance(r, BaseException)]
            try:
                for result in results:
                    if isinstance(result, BaseException):
                        raise result
                resp1, resp2 = results
                if resp1.status in (401, 403):
                    raise ConfigEntryAuthFailed(
                        f"CloverPool rejected credentials ({resp1.status}/{resp2.status})"
                    )
                if resp1.status != 200 or resp2.status != 200:
                    raise UpdateFailed(
                        f"CloverPool API error: {resp1.status}/{resp2.status}"
                    )
                worker_data = await resp1.json()
                earn_data = await resp2.json()
            finally:
                for resp in responses:
                    resp.close()

            # HTTP 200 не означает успех: при ошибке ключа API возвращает
            # err_no != 0 и пустой data — без этой проверки сенсоры молча
            # показывают нули вместо ошибки.
            for payload in (worker_data, earn_data):
                err_no = payload.get("err_no")
                if err_no:
                    message = f"CloverPool API error {err_no}: {payload.get('err_msg')}"
                    if err_no in AUTH_ERR_NOS:
                        raise ConfigEntryAuthFailed(message)
                    raise UpdateFailed(message)

            btc_usd_rate = (
                await _async_get_btc_usd_rate(
                    self._session, datetime.now(timezone.utc)
                )
                if self.fetch_rate
                else None
            )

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
        except (UpdateFailed, ConfigEntryAuthFailed):
            raise
        except Exception as err:
            raise UpdateFailed(f"Unexpected error: {err}") from err

    async def async_shutdown_safe(self) -> None:
        """Stop scheduled updates. The aiohttp session is HA's shared
        clientsession — we must NOT close it."""
        # async_shutdown — @callback в старых версиях HA и корутина
        # в новых (2024.12+); поддерживаем оба варианта.
        result = self.async_shutdown()
        if inspect.isawaitable(result):
            await result

    # Backwards-compatible alias
    async_close = async_shutdown_safe