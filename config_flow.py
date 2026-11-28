"""Config flow for BTC Pool Monitor integration."""
from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    BASE_URL,
    CONF_ACCESS_KEY,
    CONF_LOCATION_NAME,
    CONF_PUID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    WORKER_STATS_URL,
)

_LOGGER = logging.getLogger(__name__)

# Схема формы ввода. Voluptuous — стандартная библиотека HA для валидации.
STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_LOCATION_NAME): str,  # Например: "Завод"
        vol.Required(CONF_PUID): str,           # Например: "718864"
        vol.Required(CONF_ACCESS_KEY): str,     # Твой API ключ
        vol.Optional(
            CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
        ): vol.All(vol.Coerce(int), vol.Range(min=60, max=3600)),
    }
)


async def validate_api_credentials(
    hass: HomeAssistant, data: dict[str, Any]
) -> dict[str, Any]:
    """
    Validate the user input allows us to connect.
    
    Делаем тестовый запрос к API. Если ключ неверный — падаем с ошибкой.
    Это гарантирует, что пользователь не создаст "мёртвую" интеграцию.
    
    Data format:
    {
        "location_name": "Завод",
        "puid": "718864",
        "access_key": "abc123...",
        "scan_interval": 300
    }
    """
    session = async_get_clientsession(hass)
    params = {
        "access_key": data[CONF_ACCESS_KEY],
        "puid": data[CONF_PUID],
    }

    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with session.get(
            WORKER_STATS_URL, params=params, timeout=timeout
        ) as resp:
            if resp.status in (401, 403):
                raise InvalidAuth
            if resp.status != 200:
                raise CannotConnect

            try:
                result = await resp.json()
            except (ValueError, aiohttp.ClientError) as err:
                raise CannotConnect from err

            # Проверяем, что API вернул валидный ответ (а не ошибку внутри JSON)
            if "data" not in result:
                raise InvalidAuth

    except TimeoutError as err:
        raise CannotConnect from err
    except aiohttp.ClientError as err:
        raise CannotConnect from err

    # Возвращаем title — это имя, которое будет отображаться в списке интеграций
    return {"title": f"BTC Pool: {data[CONF_LOCATION_NAME]}"}


class BtcPoolMonitorConfigFlow(
    config_entries.ConfigFlow, domain=DOMAIN
):
    """Handle a config flow for BTC Pool Monitor."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> BtcPoolOptionsFlow:
        """Options flow — настройка интервала опроса и сенсора курса USD/RUB."""
        return BtcPoolOptionsFlow(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """
        Handle the initial step.
        
        Если user_input == None — значит форма ещё не заполнена, показываем её.
        Если user_input есть — валидируем и создаём config entry.
        """
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                info = await validate_api_credentials(self.hass, user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception during validation")
                errors["base"] = "unknown"
            else:
                # Уникальный ID — чтобы нельзя было добавить одну и ту же локацию дважды
                await self.async_set_unique_id(user_input[CONF_PUID])
                self._abort_if_unique_id_configured()

                # Создаём config entry — HA сохранит его и вызовет __init__.py
                return self.async_create_entry(
                    title=info["title"],
                    data=user_input,
                )

        # Показываем форму с возможными ошибками
        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )


class BtcPoolOptionsFlow(config_entries.OptionsFlow):
    """Handle options for an existing BTC Pool Monitor entry."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Save entry so we can pre-fill the form with current values."""
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SCAN_INTERVAL,
                        default=self._config_entry.options.get(
                            CONF_SCAN_INTERVAL,
                            self._config_entry.data.get(
                                CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                            ),
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=60, max=3600)),
                    vol.Optional(
                        CONF_USD_RUB_SENSOR,
                        default=self._config_entry.options.get(
                            CONF_USD_RUB_SENSOR, DEFAULT_USD_RUB_SENSOR
                        ),
                    ): str,
                }
            ),
        )


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""