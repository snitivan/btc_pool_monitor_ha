"""Тесты хранения ключа в secrets.yaml, миграции записи и манифеста."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from custom_components.btc_pool_monitor import (
    _async_resolve_access_key,
    _remove_secret_line,
    _write_secret_line,
    async_migrate_entry,
    async_remove_entry,
)
from custom_components.btc_pool_monitor.const import (
    CONF_ACCESS_KEY,
    CONF_FETCH_RATE,
    CONF_LOCATION_NAME,
    CONF_PUID,
)

MANIFEST_PATH = (
    Path(__file__).resolve().parent.parent
    / "custom_components" / "btc_pool_monitor" / "manifest.json"
)


def test_manifest_key_order():
    """Требование hassfest: domain, name, затем остальные ключи по алфавиту."""
    keys = list(json.loads(MANIFEST_PATH.read_text(encoding="utf-8")))
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])


def make_hass(tmp_path):
    async def async_add_executor_job(fn, *args):
        return fn(*args)

    return SimpleNamespace(
        async_add_executor_job=async_add_executor_job,
        config=SimpleNamespace(path=lambda name: str(tmp_path / name)),
    )


def make_entry(**overrides):
    entry = SimpleNamespace(
        unique_id="718864",
        entry_id="entry-1",
        version=2,
        minor_version=1,
        data={CONF_PUID: "718864", CONF_LOCATION_NAME: "Test"},
    )
    for key, value in overrides.items():
        setattr(entry, key, value)
    return entry


def test_write_secret_creates_file(tmp_path):
    secrets_file = tmp_path / "secrets.yaml"
    _write_secret_line(str(secrets_file), "btc_pool_monitor_718864", "test-key")
    assert secrets_file.read_text(encoding="utf-8") == "btc_pool_monitor_718864: 'test-key'\n"


def test_write_secret_replaces_only_own_key(tmp_path):
    secrets_file = tmp_path / "secrets.yaml"
    secrets_file.write_text(
        "other_secret: 'keep'\nbtc_pool_monitor_718864: 'old'\n", encoding="utf-8"
    )
    _write_secret_line(str(secrets_file), "btc_pool_monitor_718864", "new")
    content = secrets_file.read_text(encoding="utf-8")
    assert "other_secret: 'keep'" in content
    assert "btc_pool_monitor_718864: 'new'" in content
    assert "'old'" not in content


def test_write_secret_escapes_single_quotes(tmp_path):
    secrets_file = tmp_path / "secrets.yaml"
    _write_secret_line(str(secrets_file), "btc_pool_monitor_718864", "ab'cd")
    # В YAML одинарная кавычка внутри single-quoted строки удваивается
    assert secrets_file.read_text(encoding="utf-8") == "btc_pool_monitor_718864: 'ab''cd'\n"


def test_remove_secret_line(tmp_path):
    secrets_file = tmp_path / "secrets.yaml"
    secrets_file.write_text(
        "other_secret: 'keep'\nbtc_pool_monitor_718864: 'gone'\n", encoding="utf-8"
    )
    _remove_secret_line(str(secrets_file), "btc_pool_monitor_718864")
    content = secrets_file.read_text(encoding="utf-8")
    assert content == "other_secret: 'keep'\n"


def test_remove_secret_missing_file_is_noop(tmp_path):
    _remove_secret_line(str(tmp_path / "secrets.yaml"), "btc_pool_monitor_718864")


def test_resolve_key_from_secrets(tmp_path):
    (tmp_path / "secrets.yaml").write_text(
        "btc_pool_monitor_718864: 'secret-key'\n", encoding="utf-8"
    )
    hass = make_hass(tmp_path)
    assert asyncio.run(_async_resolve_access_key(hass, make_entry())) == "secret-key"


def test_resolve_key_falls_back_to_entry_data(tmp_path):
    hass = make_hass(tmp_path)
    entry = make_entry(data={CONF_PUID: "718864", CONF_ACCESS_KEY: "plain-key"})
    assert asyncio.run(_async_resolve_access_key(hass, entry)) == "plain-key"


def test_resolve_key_secrets_have_priority(tmp_path):
    (tmp_path / "secrets.yaml").write_text(
        "btc_pool_monitor_718864: 'secret-key'\n", encoding="utf-8"
    )
    hass = make_hass(tmp_path)
    entry = make_entry(data={CONF_PUID: "718864", CONF_ACCESS_KEY: "plain-key"})
    assert asyncio.run(_async_resolve_access_key(hass, entry)) == "secret-key"


def test_resolve_key_missing_everywhere(tmp_path):
    hass = make_hass(tmp_path)
    assert asyncio.run(_async_resolve_access_key(hass, make_entry())) is None


def make_migration_hass(tmp_path):
    hass = make_hass(tmp_path)

    def async_update_entry(entry, *, data=None, version=None, minor_version=None):
        if data is not None:
            entry.data = data
        if version is not None:
            entry.version = version
        if minor_version is not None:
            entry.minor_version = minor_version

    hass.config_entries = SimpleNamespace(async_update_entry=async_update_entry)
    return hass


def test_migration_v1_to_v2(tmp_path):
    hass = make_migration_hass(tmp_path)
    entry = make_entry(
        version=1,
        minor_version=0,
        data={
            CONF_PUID: "718864",
            CONF_LOCATION_NAME: "Test",
            CONF_ACCESS_KEY: "legacy-key",
        },
    )
    assert asyncio.run(async_migrate_entry(hass, entry)) is True
    assert entry.version == 2
    assert entry.minor_version == 1
    assert CONF_ACCESS_KEY not in entry.data
    assert entry.data[CONF_FETCH_RATE] is True
    content = (tmp_path / "secrets.yaml").read_text(encoding="utf-8")
    assert "btc_pool_monitor_718864: 'legacy-key'" in content


def test_migration_keeps_key_when_secrets_unwritable(tmp_path):
    # Каталог конфигурации не существует — запись в secrets.yaml невозможна
    hass = make_migration_hass(tmp_path / "missing-dir")
    entry = make_entry(
        version=1,
        minor_version=0,
        data={CONF_PUID: "718864", CONF_ACCESS_KEY: "legacy-key"},
    )
    assert asyncio.run(async_migrate_entry(hass, entry)) is True
    assert entry.version == 2
    assert entry.data[CONF_ACCESS_KEY] == "legacy-key"


def test_migration_v2_is_noop(tmp_path):
    hass = make_migration_hass(tmp_path)
    entry = make_entry()
    assert asyncio.run(async_migrate_entry(hass, entry)) is True
    assert entry.version == 2
    assert not (tmp_path / "secrets.yaml").exists()


def test_migration_future_version_rejected(tmp_path):
    hass = make_migration_hass(tmp_path)
    entry = make_entry(version=3)
    assert asyncio.run(async_migrate_entry(hass, entry)) is False


def test_remove_entry_deletes_secret(tmp_path):
    secrets_file = tmp_path / "secrets.yaml"
    secrets_file.write_text(
        "other_secret: 'keep'\nbtc_pool_monitor_718864: 'gone'\n", encoding="utf-8"
    )
    hass = make_hass(tmp_path)
    asyncio.run(async_remove_entry(hass, make_entry()))
    assert secrets_file.read_text(encoding="utf-8") == "other_secret: 'keep'\n"
