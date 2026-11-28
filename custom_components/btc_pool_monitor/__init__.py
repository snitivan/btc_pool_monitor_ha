"""The BTC Pool Monitor integration."""
from __future__ import annotations

import logging
import os

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_ACCESS_KEY,
    CONF_FETCH_RATE,
    CONF_LOCATION_NAME,
    CONF_PUID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LEGACY_DOMAINS,
    SECRET_PREFIX,
)
from .coordinator import BtcPoolCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def _async_resolve_access_key(
    hass: HomeAssistant, entry: ConfigEntry
) -> str | None:
    """Resolve the access key.

    Priority:
      1. secrets.yaml entry named btc_pool_monitor_<unique_id>
      2. legacy plaintext value in entry.data (pre-v2 entries; migration
         moves it into secrets on first setup)
    """
    secret_name = f"{SECRET_PREFIX}{entry.unique_id or entry.entry_id}"
    secrets_file = str(hass.config.path("secrets.yaml"))

    def _load_secret() -> str | None:
        if os.path.isfile(secrets_file):
            from homeassistant.util import yaml as yaml_util

            secrets = yaml_util.load_yaml(secrets_file)
            if isinstance(secrets, dict) and secret_name in secrets:
                return str(secrets[secret_name])
        return None

    try:
        secret = await hass.async_add_executor_job(_load_secret)
    except Exception:  # pylint: disable=broad-except
        _LOGGER.debug("Could not read secrets.yaml for %s", secret_name)
        secret = None

    return secret or entry.data.get(CONF_ACCESS_KEY)


async def _async_cleanup_legacy_entities(hass: HomeAssistant) -> None:
    """Remove orphaned entities left behind by the btc_ha -> btc_pool_monitor rename."""
    ent_reg = er.async_get(hass)
    removed = 0
    for entity in list(ent_reg.entities.values()):
        if entity.config_entry_id is None and any(
            entity.entity_id.startswith(f"sensor.{legacy}_")
            or entity.platform == legacy
            for legacy in LEGACY_DOMAINS
        ):
            try:
                ent_reg.async_remove(entity.entity_id)
                removed += 1
            except Exception:  # pylint: disable=broad-except
                _LOGGER.debug("Failed to remove legacy entity %s", entity.entity_id)
    if removed:
        _LOGGER.info("Removed %d orphaned legacy (btc_ha) entities", removed)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up BTC Pool Monitor from a config entry."""
    await _async_cleanup_legacy_entities(hass)

    access_key = await _async_resolve_access_key(hass, entry)
    if not access_key:
        raise ConfigEntryAuthFailed(
            "Access key not found (secrets.yaml or config entry). "
            "Please re-authenticate the integration."
        )

    scan_interval = entry.options.get(
        CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )
    coordinator = BtcPoolCoordinator(
        hass,
        access_key=access_key,
        puid=entry.data[CONF_PUID],
        location=entry.data[CONF_LOCATION_NAME],
        scan_interval=scan_interval,
        fetch_rate=entry.options.get(
            CONF_FETCH_RATE, entry.data.get(CONF_FETCH_RATE, True)
        ),
    )

    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception as err:  # pylint: disable=broad-except
        # Auth problems surface as UpdateFailed with 401/403 from the API;
        # turn them into a reauth flow instead of a permanent setup error.
        text = str(err)
        if "401" in text or "403" in text or "Invalid CloverPool" in text:
            raise ConfigEntryAuthFailed(text) from err
        raise

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    _LOGGER.info("BTC Pool Monitor setup complete for %s", entry.title)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update — reload the integration when settings change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        coordinator: BtcPoolCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.async_shutdown_safe()

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clean up the stored secret when the integration entry is deleted."""
    secret_name = f"{SECRET_PREFIX}{entry.unique_id or entry.entry_id}"
    try:
        await hass.async_add_executor_job(_remove_secret_line, str(hass.config.path("secrets.yaml")), secret_name)
    except OSError as err:
        _LOGGER.warning("Could not remove secret %s from secrets.yaml: %s", secret_name, err)


def _remove_secret_line(secrets_file: str, name: str) -> None:
    """Delete one key line from secrets.yaml (sync, runs in executor)."""
    if not os.path.isfile(secrets_file):
        return
    with open(secrets_file, "r", encoding="utf-8") as fh:
        lines = fh.readlines()
    kept = [ln for ln in lines if not ln.strip().startswith(f"{name}:")]
    if len(kept) != len(lines):
        with open(secrets_file, "w", encoding="utf-8") as fh:
            fh.writelines(kept)


def _write_secret_line(secrets_file: str, name: str, value: str) -> None:
    """Append/replace one key in secrets.yaml (sync, runs in executor)."""
    # В YAML одинарная кавычка внутри single-quoted строки экранируется удвоением
    escaped = value.replace("'", "''")
    lines: list[str] = []
    replaced = False
    if os.path.isfile(secrets_file):
        with open(secrets_file, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip().startswith(f"{name}:"):
                    lines.append(f"{name}: '{escaped}'\n")
                    replaced = True
                else:
                    lines.append(line)
    if not replaced:
        lines.append(f"{name}: '{escaped}'\n")
    with open(secrets_file, "w", encoding="utf-8") as fh:
        fh.writelines(lines)


async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Migrate old entry to the new version (v2: key in secrets).

    HA вызывает эту функцию на уровне модуля интеграции, а не на config flow.
    """
    _LOGGER.debug("Migrating %s from version %s", DOMAIN, config_entry.version)

    if config_entry.version > 2:
        # Downgrade is not supported.
        return False

    if config_entry.version == 1:
        data = {**config_entry.data}
        access_key = data.pop(CONF_ACCESS_KEY, None)
        if access_key:
            secret_name = (
                f"{SECRET_PREFIX}{config_entry.unique_id or config_entry.entry_id}"
            )
            try:
                await hass.async_add_executor_job(
                    _write_secret_line,
                    str(hass.config.path("secrets.yaml")),
                    secret_name,
                    access_key,
                )
            except OSError as err:
                _LOGGER.warning(
                    "Could not persist secret %s to secrets.yaml (%s); "
                    "keeping it in config entry data",
                    secret_name,
                    err,
                )
                data[CONF_ACCESS_KEY] = access_key
        data[CONF_FETCH_RATE] = data.get(CONF_FETCH_RATE, True)
        hass.config_entries.async_update_entry(
            config_entry, data=data, version=2, minor_version=1
        )

    _LOGGER.info(
        "Migration of %s to version %s successful", DOMAIN, config_entry.version
    )
    return True
