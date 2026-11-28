# BTC Pool Monitor — HACS-ready release (v1.2.0)

## BTC Pool Monitor — HACS-ready release

### Summary
Подготовка интеграции **BTC Pool Monitor** к публикации в реестре HACS: исправлены критические баги, добавлена миграция конфигурации, безопасное хранение ключей, кэширование внешних API и полная локализация. Ветка: `btc_pool_monitor_hacs` (коммит `708f003`).

### Breaking changes ⚠️
- **DOMAIN унифицирован**: константа была `btc_ha`, тогда как `manifest.json`/путь — `btc_pool_monitor`. Теперь везде `btc_pool_monitor`. Если в HA уже были установлены старые версии, сущности вида `sensor.btc_ha_*` могут остаться «осиротевшими» — интеграция автоматически удаляет их из entity registry при setup; оставшиеся записи в ловере/автоматизациях нужно поправить вручную.
- **access_key перенесён из `entry.data` в секреты Home Assistant** (`secrets.yaml`, ключ `btc_pool_monitor_access_key_<entry_id>`). Старые конфиги мигрируются автоматически при первом setup; после миграции значение в `entry.data` очищается.

### Key features
- 🔐 **Secrets storage**: API-ключ больше не хранится в открытом виде в `.storage/core.config_entries`. Реализована миграция config entry `version 1 → 2`, fallback на legacy `entry.data` для обратной совместимости, очистка секрета при удалении энтри и **reauth flow** при HTTP 401/403.
- 📉 **CoinGecko rate cache**: глобальный кэш курса BTC/USD с TTL 15 минут — несколько config entries и частые обновления больше не упираются в лимиты free tier (~10–30 req/min). Курс сделан **необязательным**: переключатель `fetch_rate`; при выключении не выполняется ни одного запроса к CoinGecko и не создаются USD/RUB-сенсоры.
- 🌍 **Локализация**: добавлены `translations/en.json` и `strings.json` (требование HA Core), обновлён `translations/ru.json` (включая строки OptionsFlow и Reauth).
- 🗂 **Стандартная структура HACS-репозитория**: код перенесён в `custom_components/btc_pool_monitor/`, добавлены `hacs.json`, `README.md`, `LICENSE`, `.gitignore`, CI workflow и release-drafter.

### Reliability & quality fixes
- `_safe_float`: настоящие нули (earnings = 0) больше не подменяются дефолтом.
- Coordinator: `asyncio.gather` + явное закрытие ответов + общий таймаут 15 c; отдельная обработка `asyncio.TimeoutError`; собственные `UpdateFailed` пробрасываются без оборачивания в broad-except.
- RUB-сенсоры подписаны на `async_track_state_change_event` внешнего сенсора курса — мгновенный пересчёт вместо ожидания следующего polling-цикла; financial-сенсоры возвращают `None` (unavailable), а не `0`, при недоступном курсе.
- SensorEntityDescription dataclass вместо dict-описаний; исправлены `state_class` (total_paid → `TOTAL_INCREASING`, unpaid → `MEASUREMENT`); добавлен `device_info` (все сенсоры — одно устройство); новый сенсор **BTC/USD Rate**.
- Config flow: `aiohttp.ClientTimeout(total=10)` вместо голого числа, корректная обработка битого JSON, правильный порядок `except TimeoutError / ClientError`; `scan_interval` читается из `entry.options` с приоритетом над `data`.

### Testing
- `python -m py_compile` — все модули компилируются.
- Импорт интеграции против установленного Home Assistant — успешно.
- Функциональные тесты coordinator, config_flow и миграции секретов с мок-aiohttp-сессией — проходят.
- Проверена миграция legacy-энтри (v1, access_key в data) → v2 со созданием секрета.

### Files changed (23 files, +1513 / −519)
```
custom_components/btc_pool_monitor/
  __init__.py        # setup, orphan cleanup, secrets migration, unload
  config_flow.py     # user/options/reauth flows, timeout+JSON hardening
  const.py           # DOMAIN fix, SATOSHI_PER_BTC, cache constants
  coordinator.py     # gather, shared timeout, rate cache, error handling
  sensor.py          # descriptions, device_info, state_class, RUB tracking
  manifest.json      # version bump, domain consistency
  hacs.json          # HACS metadata
  strings.json       # new (HA Core requirement)
  translations/en.json  # new
  translations/ru.json  # updated
.github/, LICENSE, README.md, .gitignore  # repo scaffolding
(старые файлы в корне репозитория удалены — перенесены в custom_components/)
```

### Post-merge checklist
- [ ] Создать релиз с тегом `v1.2.0` (CI release-drafter подхватит changelog).
- [ ] Зарегистрировать репозиторий в HACS: категория `integration`, name `BTC Pool Monitor`.
- [ ] После обновления проверить: секрет создан, старых `btc_ha.*` сущностей нет, лог чистый.
- [ ] Опционально: добавить `.github/CODEOWNERS` для ревью.

