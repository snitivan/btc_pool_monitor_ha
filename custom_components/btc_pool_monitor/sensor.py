"""Platform for CloverPool sensors."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_FETCH_RATE,
    CONF_USD_RUB_SENSOR,
    CURRENCY_BTC,
    DEFAULT_USD_RUB_SENSOR,
    DOMAIN,
)
from .coordinator import BtcPoolCoordinator

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class CloverPoolSensorEntityDescription(SensorEntityDescription):
    """Describes CloverPool sensor entity."""


# Имена сенсоров берутся из переводов (strings.json / translations/*.json)
# по translation_key, поэтому name= здесь не задаём.
# Базовые сенсоры майнинга
SENSOR_DESCRIPTIONS: tuple[CloverPoolSensorEntityDescription, ...] = (
    CloverPoolSensorEntityDescription(
        key="hashrate_15m",
        translation_key="hashrate_15m",
        native_unit_of_measurement="TH/s",
        icon="mdi:flash",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    CloverPoolSensorEntityDescription(
        key="hashrate_24h",
        translation_key="hashrate_24h",
        native_unit_of_measurement="TH/s",
        icon="mdi:flash-outline",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    # Единица "pcs" должна совпадать с исторической статистикой legacy-версии
    # интеграции, иначе HA выдаёт ошибку смены единицы измерения.
    CloverPoolSensorEntityDescription(
        key="workers_active",
        translation_key="workers_active",
        native_unit_of_measurement="pcs",
        icon="mdi:server",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    CloverPoolSensorEntityDescription(
        key="workers_inactive",
        translation_key="workers_inactive",
        native_unit_of_measurement="pcs",
        icon="mdi:server-off",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    CloverPoolSensorEntityDescription(
        key="workers_dead",
        translation_key="workers_dead",
        native_unit_of_measurement="pcs",
        icon="mdi:server-network-off",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    CloverPoolSensorEntityDescription(
        key="earnings_today",
        translation_key="earnings_today",
        native_unit_of_measurement=CURRENCY_BTC,
        icon="mdi:currency-btc",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=8,
    ),
    CloverPoolSensorEntityDescription(
        key="earnings_yesterday",
        translation_key="earnings_yesterday",
        native_unit_of_measurement=CURRENCY_BTC,
        icon="mdi:currency-btc",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=8,
    ),
    CloverPoolSensorEntityDescription(
        key="total_paid",
        translation_key="total_paid",
        native_unit_of_measurement=CURRENCY_BTC,
        icon="mdi:currency-btc",
        device_class=SensorDeviceClass.MONETARY,
        # monetary допускает только total/None, не total_increasing
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=8,
    ),
    # Баланс и курс — measurement; device_class monetary несовместим
    # с measurement в HA, поэтому не задаём его здесь.
    CloverPoolSensorEntityDescription(
        key="unpaid",
        translation_key="unpaid",
        native_unit_of_measurement=CURRENCY_BTC,
        icon="mdi:cash-minus",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=8,
    ),
    CloverPoolSensorEntityDescription(
        key="btc_usd_rate",
        translation_key="btc_usd_rate",
        native_unit_of_measurement="USD",
        icon="mdi:chart-line",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
)

# Финансовые сенсоры (USD, RUB).
# unpaid_* — баланс, может уменьшаться после выплаты, поэтому MEASUREMENT.
FINANCIAL_SENSOR_DESCRIPTIONS: tuple[CloverPoolSensorEntityDescription, ...] = (
    CloverPoolSensorEntityDescription(
        key="earnings_today_usd",
        translation_key="earnings_today_usd",
        native_unit_of_measurement="USD",
        icon="mdi:currency-usd",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
    ),
    CloverPoolSensorEntityDescription(
        key="earnings_today_rub",
        translation_key="earnings_today_rub",
        native_unit_of_measurement="RUB",
        icon="mdi:currency-rub",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
    ),
    CloverPoolSensorEntityDescription(
        key="unpaid_usd",
        translation_key="unpaid_usd",
        native_unit_of_measurement="USD",
        icon="mdi:currency-usd",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    CloverPoolSensorEntityDescription(
        key="unpaid_rub",
        translation_key="unpaid_rub",
        native_unit_of_measurement="RUB",
        icon="mdi:currency-rub",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up CloverPool sensors based on a config entry."""
    coordinator: BtcPoolCoordinator = hass.data[DOMAIN][entry.entry_id]
    usd_rub_sensor = entry.options.get(
        CONF_USD_RUB_SENSOR,
        entry.data.get(CONF_USD_RUB_SENSOR, DEFAULT_USD_RUB_SENSOR),
    )
    fetch_rate = entry.options.get(
        CONF_FETCH_RATE, entry.data.get(CONF_FETCH_RATE, True)
    )

    # Without the BTC/USD rate the USD/RUB conversions and the rate sensor
    # itself are meaningless — skip creating them entirely.
    base_descriptions = SENSOR_DESCRIPTIONS
    financial_descriptions = FINANCIAL_SENSOR_DESCRIPTIONS
    if not fetch_rate:
        base_descriptions = tuple(
            d for d in base_descriptions if d.key != "btc_usd_rate"
        )
        financial_descriptions = ()

    entities: list[SensorEntity] = [
        CloverPoolSensor(coordinator, desc) for desc in base_descriptions
    ]
    entities.extend(
        CloverPoolFinancialSensor(coordinator, desc, usd_rub_sensor)
        for desc in financial_descriptions
    )

    # update_before_add не нужен: __init__.py уже сделал
    # async_config_entry_first_refresh() до загрузки платформы
    async_add_entities(entities)


class CloverPoolSensor(CoordinatorEntity[BtcPoolCoordinator], SensorEntity):
    """Representation of a CloverPool sensor."""

    _attr_has_entity_name = True
    entity_description: CloverPoolSensorEntityDescription

    def __init__(
        self,
        coordinator: BtcPoolCoordinator,
        description: CloverPoolSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._data_key = description.key
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{coordinator.puid}_{self._data_key}"

    @property
    def native_value(self) -> float | int | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._data_key)

    @property
    def device_info(self) -> DeviceInfo:
        """Все сенсоры одной локации группируем в одно устройство."""
        return self.coordinator.device_info


class CloverPoolFinancialSensor(CoordinatorEntity[BtcPoolCoordinator], SensorEntity):
    """
    Financial sensor that converts BTC earnings to USD/RUB.

    USD = BTC * btc_usd_rate (курс CoinGecko из coordinator)
    RUB = BTC * btc_usd_rate * usd_rub_rate (внешний сенсор курса ЦБ РФ)

    Для RUB-сенсоров подписываемся на изменения состояния внешнего сенсора
    курса, чтобы значение пересчитывалось сразу, а не только по ходу
    опроса пула.
    """

    _attr_has_entity_name = True
    entity_description: CloverPoolSensorEntityDescription

    def __init__(
        self,
        coordinator: BtcPoolCoordinator,
        description: CloverPoolSensorEntityDescription,
        usd_rub_sensor: str,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._data_key = description.key
        self._usd_rub_sensor = usd_rub_sensor
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{coordinator.puid}_{self._data_key}"

    @callback
    def _async_rate_changed(self, event: Event) -> None:
        """Пересчёт значения при изменении курса внешнего сенсора."""
        old_state, new_state = event.data.get("old_state"), event.data.get("new_state")
        # Игнорируем шум: пишем состояние только если число реально изменилось
        try:
            old_val = float(old_state.state) if old_state else None
            new_val = float(new_state.state) if new_state else None
        except (TypeError, ValueError):
            old_val = new_val = None
        if old_val == new_val:
            return
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Подписываемся на изменения курса USD/RUB для RUB-сенсоров."""
        await super().async_added_to_hass()
        if self._data_key.endswith("_rub"):
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, [self._usd_rub_sensor], self._async_rate_changed
                )
            )

    @property
    def device_info(self) -> DeviceInfo:
        """Все сенсоры одной локации группируем в одно устройство."""
        return self.coordinator.device_info

    def _base_btc_amount(self) -> float | None:
        """Определяет базовую сумму в BTC для данного финансового сенсора."""
        if not self.coordinator.data:
            return None
        if "earnings_today" in self._data_key:
            return self.coordinator.data.get("earnings_today")
        if "unpaid" in self._data_key:
            return self.coordinator.data.get("unpaid")
        return None

    @property
    def native_value(self) -> float | None:
        """Calculate financial value based on BTC earnings and exchange rates."""
        btc_earnings = self._base_btc_amount()
        if btc_earnings is None:
            return None

        btc_usd_rate = self.coordinator.data.get("btc_usd_rate") or 0
        if not btc_usd_rate:
            # Курс BTC/USD ещё не получен — значение недоступно
            return None

        if self._data_key.endswith("_usd"):
            return round(btc_earnings * btc_usd_rate, 2)

        if self._data_key.endswith("_rub"):
            rate_state = self.hass.states.get(self._usd_rub_sensor)
            if (
                rate_state is None
                or rate_state.state in (None, "unknown", "unavailable")
            ):
                return None
            try:
                usd_rub_rate = float(rate_state.state)
            except (ValueError, TypeError):
                _LOGGER.debug("Invalid USD/RUB rate state: %r", rate_state.state)
                return None
            return round(btc_earnings * btc_usd_rate * usd_rub_rate, 2)

        return None
