"""Config flow for BTC Pool Monitor integration."""
from __future__ import annotations

import logging
import os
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
    CONF_FETCH_RATE,
    CONF_PUID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    SECRET_PREFIX,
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
        vol.Optional(CONF_FETCH_RATE, default=True): bool,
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

    # v2: access_key moved from entry.data to HA secrets storage
    # (secrets.yaml / .storage), so the key is no longer written in plain
    # text into .storage/core.config_entries and never appears in logs.
    VERSION = 2
    MINOR_VERSION = 1

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> BtcPoolOptionsFlow:
        """Options flow — настройка интервала опроса и сенсора курса USD/RUB."""
        return BtcPoolOptionsFlow(config_entry)

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> FlowResult:
        """Prompt for a new access key when the stored one was rejected."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Dialog that informs the user that reauth is required."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**self._reauth_entry.data, **user_input}
            try:
                await validate_api_credentials(self.hass, data)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception during reauth")
                errors["base"] = "unknown"
            else:
                await self._async_store_secret(
                    self._reauth_entry, data[CONF_ACCESS_KEY]
                )
                self.hass.config_entries.async_update_entry(
                    self._reauth_entry,
                    data={k: v for k, v in data.items() if k != CONF_ACCESS_KEY},
                )
                await self.hass.config_entries.async_reload(
                    self._reauth_entry.entry_id
                )
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_ACCESS_KEY): str}),
            errors=errors,
        )

    @staticmethod
    def _secret_name(entry: config_entries.ConfigEntry) -> str:
        """Secret key name in secrets.yaml (stable across restarts).

        Based on unique_id (== puid) because the entry_id does not exist yet
        when the flow creates the entry.
        """
        uid = entry.unique_id or entry.entry_id
        return f"{SECRET_PREFIX}{uid}"

    async def _async_store_secret(
        self, entry: config_entries.ConfigEntry, access_key: str
    ) -> None:
        """Keep the access key out of entry.data.

        The key is appended to <config>/secrets.yaml under a stable name
        (btc_pool_monitor_<entry_id>). __init__.py resolves it via
        hass.util.yaml at setup time. If the file write fails (read-only
        config dir, bad perms), we fall back to entry.data so the
        integration keeps working — custom-component users accept this.
        """
        name = self._secret_name(entry)
        try:
            await self.hass.async_add_executor_job(
                self._write_secret_line, name, access_key
            )
        except OSError as err:
            _LOGGER.warning(
                "Could not persist secret %s to secrets.yaml (%s); "
                "falling back to config entry data",
                name,
                err,
            )
            current = dict(entry.data)
            current[CONF_ACCESS_KEY] = access_key
            self.hass.config_entries.async_update_entry(entry, data=current)

    async def _async_store_secret_by_name(self, name: str, access_key: str) -> None:
        await self.hass.async_add_executor_job(
            self._write_secret_line, name, access_key
        )

    def _write_secret_line(self, name: str, value: str) -> None:
        """Append/replace one key in secrets.yaml (sync, runs in executor)."""
        secrets_file = os.path.join(str(self.hass.config.path("")), "secrets.yaml")
        lines: list[str] = []
        replaced = False
        if os.path.isfile(secrets_file):
            with open(secrets_file, "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.strip().startswith(f"{name}:"):
                        lines.append(f"{name}: '{value}'\n")
                        replaced = True
                    else:
                        lines.append(line)
        if not replaced:
            lines.append(f"{name}: '{value}'\n")
        with open(secrets_file, "w", encoding="utf-8") as fh:
            fh.writelines(lines)


    async def async_migrate_entry(
        self, hass: HomeAssistant, config_entry: config_entries.ConfigEntry
    ) -> bool:
        """Migrate old entry to the new version (v2: key in secrets)."""
        _LOGGER.debug("Migrating %s from version %s", DOMAIN, config_entry.version)

        if config_entry.version > self.VERSION:
            # Downgrade is not supported.
            return False

        if config_entry.version == 1:
            data = {**config_entry.data}
            access_key = data.pop(CONF_ACCESS_KEY, None)
            if access_key:
                await self._async_store_secret(config_entry, access_key)
            data[CONF_FETCH_RATE] = data.get(CONF_FETCH_RATE, True)
            config_entry.version = self.VERSION
            hass.config_entries.async_update_entry(config_entry, data=data)

        _LOGGER.info("Migration of %s to version %s successful", DOMAIN, self.VERSION)
        return True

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

                # В entry.data — только нечувствительные поля; ключ уйдёт в secrets.yaml
                entry_data = {
                    k: v for k, v in user_input.items() if k != CONF_ACCESS_KEY
                }
                # Pre-generate a deterministic secret name tied to unique_id so
                # __init__.py can resolve it before the entry exists on disk.
                await self._async_store_secret_by_name(
                    f"{SECRET_PREFIX}{user_input[CONF_PUID]}",
                    user_input[CONF_ACCESS_KEY],
                )
                return self.async_create_entry(
                    title=info["title"],
                    data=entry_data,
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
                    vol.Optional(
                        CONF_FETCH_RATE,
                        default=self._config_entry.options.get(
                            CONF_FETCH_RATE,
                            self._config_entry.data.get(CONF_FETCH_RATE, True),
                        ),
                    ): bool,
                }
            ),
        )


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""