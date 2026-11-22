"""Platform for BTC Pool sensors."""
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

# Описание всех сенсоров — DRY: одна структура вместо 8 классов
SENSOR_DESCRIPTIONS = [
    {"key": "hashrate_15m", "name": "Hashrate 15m", "unit": "TH/s", "icon": "mdi:memory"},
    {"key": "hashrate_24h", "name": "Hashrate 24h", "unit": "TH/s", "icon": "mdi:memory"},
    {"key": "workers_active", "name": "Active Workers", "unit": "pcs", "icon": "mdi:server"},
    {"key": "workers_inactive", "name": "Inactive Workers", "unit": "pcs", "icon": "mdi:server-off"},
    {"key": "workers_dead", "name": "Dead Workers", "unit": "pcs", "icon": "mdi:server-network-off"},
    {"key": "earnings_today", "name": "Earnings Today", "unit": "BTC", "icon": "mdi:bitcoin"},
    {"key": "earnings_yesterday", "name": "Earnings Yesterday", "unit": "BTC", "icon": "mdi:bitcoin"},
    {"key": "total_paid", "name": "Total Paid", "unit": "BTC", "icon": "mdi:cash"},
    {"key": "unpaid", "name": "Unpaid", "unit": "BTC", "icon": "mdi:cash-minus"},
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors based on a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    entities = [
        BtcPoolSensor(coordinator, desc)
        for desc in SENSOR_DESCRIPTIONS
    ]
    async_add_entities(entities, update_before_add=True)


class BtcPoolSensor(CoordinatorEntity, SensorEntity):
    """Representation of a BTC Pool sensor."""

    _attr_has_entity_name = True  # Современный стандарт HA

    def __init__(self, coordinator, description: dict) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._data_key = description["key"]
        
        # Имя формируется как "Завод Hashrate 15m" — красиво в UI
        self._attr_name = f"{coordinator.location} {description['name']}"
        self._attr_unique_id = f"{coordinator.puid}_{self._data_key}"
        self._attr_native_unit_of_measurement = description["unit"]
        self._attr_icon = description["icon"]

        # Для BTC — правильная device class
        if description["unit"] == "BTC":
            self._attr_device_class = SensorDeviceClass.MONETARY
            self._attr_state_class = SensorStateClass.TOTAL
            self._attr_suggested_display_precision = 8

    @property
    def native_value(self):
        """Return the state of the sensor."""
        return self.coordinator.data.get(self._data_key) if self.coordinator.data else None