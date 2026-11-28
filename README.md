![Скриншот интеграции](screenshots/1.png)
# BTC Pool Monitor

Мониторинг майнинг-пула CloverPool в Home Assistant: хешрейт, воркеры, заработки в BTC и пересчёт в USD/RUB. Данные берутся из API пула, курс BTC/USD — из CoinGecko.

[![Добавить в Home Assistant](https://img.shields.io/badge/%D0%94%D0%BE%D0%B1%D0%B0%D0%B2%D0%B8%D1%82%D1%8C_%D0%B2-Home_Assistant-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white)](https://my.home-assistant.io/redirect/hacs_repository/?owner=snitivan&repository=btc_pool_monitor_ha&category=integration)

**Важно:** часть кода интеграции создана с участием ИИ. Возможны баги.

## Возможности
- 📊 Хешрейт (15м / 24ч), активные/неактивные/мёртвые воркеры
- ₿ Заработки: сегодня, вчера, всего выплачено, неоплаченный баланс — в BTC
- 💵 Пересчёт в USD (курс CoinGecko, глобальный кеш 15 мин — не упираемся в free tier)
- ₽ Пересчёт в RUB через внешний сенсор курса USD/RUB (по умолчанию `sensor.cbr_usd_rate`, настраивается)
- 🔑 Access Key хранится в `secrets.yaml`, а не в `.storage/core.config_entries`
- ♻️ Автомиграция со старых версий + удаление осиротевших сущностей `btc_ha.*`
- 🌐 RU/EN локализация, reauth-flow при отклонении ключа API

## Установка через HACS
1. HACS → Integrations → ⋮ → Custom repositories → Add: `https://github.com/snitivan/btc_pool_monitor_ha`, категория **Integration**
2. Найти "BTC Pool Monitor" → Install → перезапустить HA
3. Настройки → Устройства → Интеграции → Add Integration → BTC Pool Monitor

## Конфигурация
| Поле | Описание |
|---|---|
| Location name | Название локации (заголовок устройства) |
| PUID | ID аккаунта пула CloverPool |
| Access Key | Ключ из личного кабинета (сохраняется в `secrets.yaml` как `btc_pool_monitor_<puid>`) |
| Scan interval | Интервал опроса, 60–3600 сек (по умолчанию 300) |
| Fetch BTC/USD rate | Выключите, чтобы не обращаться к CoinGecko и не создавать USD/RUB-сенсоры |

В **Options** можно поменять интервал, entity_id сенсора USD/RUB и переключить курс.

## Сенсоры
`sensor.<puid>_hashrate_15m`, `_hashrate_24h`, `_workers_active|inactive|dead`,
`_earnings_today`, `_earnings_yesterday`, `_total_paid`, `_unpaid`,
`_btc_usd_rate`, `_earnings_today_usd`, `_earnings_today_rub`, `_unpaid_usd`, `_unpaid_rub`

## Обновление со старой версии (domain `btc_ha`)
При первом setup интеграция сама удаляет осиротевшие сущности `btc_ha.*` из реестра
и мигрирует config entry (v1→v2): ключ переезжает в `secrets.yaml`.
Если вы используете ключ в автоматизациях — обновите entity_id (сменилась префикс-часть имени).

## Лимиты API
CoinGecko free tier ≈ 10–30 запросов/мин. Курс BTC/USD кешируется глобально на 15 минут
для всех config entries сразу, поэтому несколько пулов и частый poll-интервал лимит не превышают.

## Лицензия
MIT
