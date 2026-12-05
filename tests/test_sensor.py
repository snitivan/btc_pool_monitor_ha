"""Тесты описаний сенсоров, переводов и вычисления значений."""

import json
from pathlib import Path
from types import SimpleNamespace

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass

from custom_components.btc_pool_monitor.const import DOMAIN
from custom_components.btc_pool_monitor.sensor import (
    FINANCIAL_SENSOR_DESCRIPTIONS,
    SENSOR_DESCRIPTIONS,
    CloverPoolFinancialSensor,
    CloverPoolSensor,
)

PACKAGE_DIR = (
    Path(__file__).resolve().parent.parent / "custom_components" / "btc_pool_monitor"
)
ALL_DESCRIPTIONS = SENSOR_DESCRIPTIONS + FINANCIAL_SENSOR_DESCRIPTIONS

COORD_DATA = {
    "hashrate_15m": 120.5,
    "earnings_today": 0.0015,
    "unpaid": 0.0025,
    "btc_usd_rate": 100000,
}


_DEFAULT = object()


def make_coordinator(data=_DEFAULT):
    return SimpleNamespace(
        puid="718864",
        data=COORD_DATA if data is _DEFAULT else data,
        device_info={"identifiers": {(DOMAIN, "718864")}},
    )


def make_sensor(key, data=_DEFAULT):
    description = next(d for d in SENSOR_DESCRIPTIONS if d.key == key)
    return CloverPoolSensor(make_coordinator(data), description)


def make_financial_sensor(key, data=_DEFAULT, rate_state=None):
    description = next(d for d in FINANCIAL_SENSOR_DESCRIPTIONS if d.key == key)
    entity = CloverPoolFinancialSensor(make_coordinator(data), description, "sensor.cbr_usd_rate")
    states = {} if rate_state is None else {"sensor.cbr_usd_rate": SimpleNamespace(state=rate_state)}
    entity.hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity_id: states.get(entity_id)))
    return entity


def test_translation_files_cover_all_sensors():
    keys = {d.key for d in ALL_DESCRIPTIONS}
    for rel in ("strings.json", "translations/ru.json", "translations/en.json"):
        content = json.loads((PACKAGE_DIR / rel).read_text(encoding="utf-8"))
        translated = set(content["entity"]["sensor"])
        assert translated == keys, f"{rel}: {keys ^ translated}"


def test_translation_key_matches_key():
    for description in ALL_DESCRIPTIONS:
        assert description.translation_key == description.key, description.key


def test_worker_sensors_keep_pcs_unit():
    # Единица "pcs" должна совпадать с исторической статистикой legacy-версии,
    # иначе HA выдаёт ошибку смены единицы измерения.
    for key in ("workers_active", "workers_inactive", "workers_dead"):
        description = next(d for d in SENSOR_DESCRIPTIONS if d.key == key)
        assert description.native_unit_of_measurement == "pcs", key
        assert description.state_class is SensorStateClass.MEASUREMENT, key


def test_monetary_sensors_use_total_state_class():
    # monetary допускает только total/None, не measurement и не total_increasing
    for key in ("earnings_today", "earnings_yesterday", "total_paid",
                "earnings_today_usd", "earnings_today_rub"):
        description = next(d for d in ALL_DESCRIPTIONS if d.key == key)
        assert description.device_class is SensorDeviceClass.MONETARY, key
        assert description.state_class is SensorStateClass.TOTAL, key


def test_balance_sensors_are_measurement_without_monetary():
    # Баланс может уменьшаться после выплаты; monetary несовместим с measurement
    for key in ("unpaid", "unpaid_usd", "unpaid_rub"):
        description = next(d for d in ALL_DESCRIPTIONS if d.key == key)
        assert description.device_class is None, key
        assert description.state_class is SensorStateClass.MEASUREMENT, key


def test_unique_id_and_device_info():
    for description in ALL_DESCRIPTIONS:
        coordinator = make_coordinator()
        if description in FINANCIAL_SENSOR_DESCRIPTIONS:
            entity = CloverPoolFinancialSensor(coordinator, description, "sensor.cbr_usd_rate")
        else:
            entity = CloverPoolSensor(coordinator, description)
        assert entity.unique_id == f"718864_{description.key}"
        assert entity.device_info is coordinator.device_info


def test_native_value_from_coordinator():
    assert make_sensor("hashrate_15m").native_value == 120.5
    assert make_sensor("hashrate_15m", data=None).native_value is None
    assert make_sensor("hashrate_15m", data={}).native_value is None


def test_usd_conversion():
    assert make_financial_sensor("earnings_today_usd").native_value == 150.0
    assert make_financial_sensor("unpaid_usd").native_value == 250.0


def test_rub_conversion_uses_external_rate():
    assert make_financial_sensor("earnings_today_rub", rate_state="90.0").native_value == 13500.0
    assert make_financial_sensor("unpaid_rub", rate_state="90.0").native_value == 22500.0


def test_rub_without_external_sensor():
    assert make_financial_sensor("earnings_today_rub").native_value is None


def test_rub_invalid_rate_state():
    for state in ("unknown", "unavailable", "abc"):
        assert make_financial_sensor("earnings_today_rub", rate_state=state).native_value is None


def test_financial_without_btc_usd_rate():
    for rate in (None, 0):
        data = {**COORD_DATA, "btc_usd_rate": rate}
        assert make_financial_sensor("earnings_today_usd", data=data).native_value is None
        assert make_financial_sensor("earnings_today_rub", data=data, rate_state="90.0").native_value is None


def test_financial_without_coordinator_data():
    assert make_financial_sensor("earnings_today_usd", data=None).native_value is None


def test_rate_changed_callback_ignores_noise():
    entity = make_financial_sensor("earnings_today_rub", rate_state="90.0")
    calls = []
    entity.async_write_ha_state = lambda: calls.append(True)

    def event(old, new):
        return SimpleNamespace(data={
            "old_state": None if old is None else SimpleNamespace(state=old),
            "new_state": None if new is None else SimpleNamespace(state=new),
        })

    entity._async_rate_changed(event("90.0", "91.0"))
    assert len(calls) == 1

    entity._async_rate_changed(event("91.0", "91.0"))
    assert len(calls) == 1

    entity._async_rate_changed(event(None, "91.0"))
    assert len(calls) == 2

    # Нечисловые состояния с обеих сторон — шума нет, пересчёт не нужен
    entity._async_rate_changed(event("abc", "def"))
    assert len(calls) == 2
