"""The BTC Pool Monitor integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import (
    CONF_ACCESS_KEY,
    CONF_LOCATION_NAME,
    CONF_PUID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import BtcPoolCoordinator

_LOGGER = logging.getLogger(__name__)

# Список платформ, которые мы используем. 
# Если добавишь binary_sensor, switch — просто допиши сюда.
PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """
    Set up BTC Pool Monitor from a config entry.
    
    Вызывается HA при загрузке интеграции или при добавлении через UI.
    """
    # 1. Создаём Coordinator — он будет опрашивать API
    scan_interval = entry.options.get(
        CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )
    coordinator = BtcPoolCoordinator(
        hass,
        access_key=entry.data[CONF_ACCESS_KEY],
        puid=entry.data[CONF_PUID],
        location=entry.data[CONF_LOCATION_NAME],
        scan_interval=scan_interval,
    )

    # 2. Делаем первый запрос сразу, чтобы сенсоры появились с данными
    await coordinator.async_config_entry_first_refresh()

    # 3. Сохраняем coordinator в hass.data — sensor.py его подхватит
    # (до forward_setups, иначе platform не найдёт его)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # 4. Forward setup — говорим HA загрузить sensor.py для этого entry
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # 5. Регистрируем listener для обновления опций (если добавишь OptionsFlow)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    _LOGGER.info("BTC Pool Monitor setup complete for %s", entry.title)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update — перезагружаем интеграцию при изменении настроек."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """
    Unload a config entry.
    
    Вызывается при удалении интеграции через UI.
    Чистим за собой: закрываем сенсоры, coordinator, сессию.
    """
    # Выгружаем все платформы (sensor)
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    
    if unload_ok:
        coordinator: BtcPoolCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_close()

    return unload_ok