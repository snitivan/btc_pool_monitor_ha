"""Platform for CloverPool sensors."""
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

# Базовые сенсоры майнинга
SENSOR_DESCRIPTIONS = [
    {"key": "hashrate_15m", "name": "Hashrate 15m", "unit": "TH/s", "icon": "mdi:flash", "state_class": SensorStateClass.MEASUREMENT, "precision": 2},
    {"key": "hashrate_24h", "name": "Hashrate 24h", "unit": "TH/s", "icon": "mdi:flash-outline", "state_class": SensorStateClass.MEASUREMENT, "precision": 2},
    {"key": "workers_active", "name": "Active Workers", "unit": "pcs", "icon": "mdi:server", "state_class": SensorStateClass.MEASUREMENT, "precision": 0},
    {"key": "workers_inactive", "name": "Inactive Workers", "unit": "pcs", "icon": "mdi:server-off", "state_class": SensorStateClass.MEASUREMENT, "precision": 0},
    {"key": "workers_dead", "name": "Dead Workers", "unit": "pcs", "icon": "mdi:server-network-off", "state_class": SensorStateClass.MEASUREMENT, "precision": 0},
    {"key": "earnings_today", "name": "Earnings Today", "unit": "BTC", "icon": "mdi:currency-btc", "state_class": SensorStateClass.TOTAL, "precision": 8},
    {"key": "earnings_yesterday", "name": "Earnings Yesterday", "unit": "BTC", "icon": "mdi:currency-btc", "state_class": SensorStateClass.TOTAL, "precision": 8},
    {"key": "total_paid", "name": "Total Paid", "unit": "BTC", "icon": "mdi:currency-btc", "state_class": SensorStateClass.TOTAL, "precision": 8},
    {"key": "unpaid", "name": "Unpaid", "unit": "BTC", "icon": "mdi:cash-minus", "state_class": SensorStateClass.TOTAL, "precision": 8},
]

# Финансовые сенсоры (USD, RUB)
FINANCIAL_SENSOR_DESCRIPTIONS = [
    {"key": "earnings_today_usd", "name": "Earnings Today USD", "unit": "USD", "icon": "mdi:currency-usd", "state_class": SensorStateClass.TOTAL, "precision": 2},
    {"key": "earnings_today_rub", "name": "Earnings Today RUB", "unit": "RUB", "icon": "mdi:currency-rub", "state_class": SensorStateClass.TOTAL, "precision": 2},
    {"key": "unpaid_usd", "name": "Unpaid USD", "unit": "USD", "icon": "mdi:currency-usd", "state_class": SensorStateClass.TOTAL, "precision": 2},
    {"key": "unpaid_rub", "name": "Unpaid RUB", "unit": "RUB", "icon": "mdi:currency-rub", "state_class": SensorStateClass.TOTAL, "precision": 2},
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up CloverPool sensors based on a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    entities = []
    
    # Базовые сенсоры
    for desc in SENSOR_DESCRIPTIONS:
        entities.append(CloverPoolSensor(coordinator, desc))
    
    # Финансовые сенсоры (USD, RUB)
    for desc in FINANCIAL_SENSOR_DESCRIPTIONS:
        entities.append(CloverPoolFinancialSensor(coordinator, desc))
    
    async_add_entities(entities, update_before_add=True)


class CloverPoolSensor(CoordinatorEntity, SensorEntity):
    """Representation of a CloverPool sensor."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, description: dict) -> None:
        super().__init__(coordinator)
        self._data_key = description["key"]
        self._attr_name = description["name"]
        self._attr_unique_id = f"{coordinator.puid}_{self._data_key}"
        self._attr_native_unit_of_measurement = description["unit"]
        self._attr_icon = description["icon"]
        self._attr_state_class = description["state_class"]
        self._attr_suggested_display_precision = description["precision"]

        if description["unit"] == "BTC":
            self._attr_device_class = SensorDeviceClass.MONETARY

    @property
    def native_value(self):
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._data_key)


class CloverPoolFinancialSensor(CoordinatorEntity, SensorEntity):
    """
    Financial sensor that converts BTC to USD/RUB.
    
    USD = BTC * btc_usd_rate
    RUB = BTC * btc_usd_rate * usd_rub_rate (из внешнего сенсора ЦБ РФ)
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator, description: dict) -> None:
        super().__init__(coordinator)
        self._data_key = description["key"]
        self._attr_name = description["name"]
        self._attr_unique_id = f"{coordinator.puid}_{self._data_key}"
        self._attr_native_unit_of_measurement = description["unit"]
        self._attr_icon = description["icon"]
        self._attr_state_class = description["state_class"]
        self._attr_suggested_display_precision = description["precision"]
        self._attr_device_class = SensorDeviceClass.MONETARY

    @property
    def native_value(self):
        """Calculate financial value based on BTC earnings and exchange rates."""
        if not self.coordinator.data:
            return None
        
        # Определяем базовый BTC-сенсор
        if "earnings_today" in self._data_key:
            btc_earnings = self.coordinator.data.get("earnings_today", 0)
        elif "unpaid" in self._data_key:
            btc_earnings = self.coordinator.data.get("unpaid", 0)
        else:
            return None
        
        # Курс BTC/USD из coordinator
        btc_usd_rate = self.coordinator.data.get("btc_usd_rate", 0)
        
        if "usd" in self._data_key:
            # USD = BTC * btc_usd_rate
            return round(btc_earnings * btc_usd_rate, 2)
        
        elif "rub" in self._data_key:
            # RUB = BTC * btc_usd_rate * usd_rub_rate
            # usd_rub_rate берём из внешнего сенсора ЦБ РФ
            usd_rub_rate_str = self.hass.states.get("sensor.cbr_usd_rate")
            if usd_rub_rate_str is None:
                return None
            try:
                usd_rub_rate = float(usd_rub_rate_str.state)
            except (ValueError, TypeError):
                return None
            return round(btc_earnings * btc_usd_rate * usd_rub_rate, 2)
        
        return None