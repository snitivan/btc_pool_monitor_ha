# BTC Pool Monitor — HACS-ready release (v1.2.0)

## Summary
Приведение репозитория к структуре эталонного `snitivan/ha-kursometr_pro`: единый стиль оформления, CI-валидация HACS/hassfest, каркас тестов и документации. Функциональный код интеграции v1.2.0 без изменений.

## Структура (по образцу ha-kursometr_pro)
```
.github/workflows/validate.yml   # hacs/action + hassfest (вместо ci/release-drafter)
brand/, icon.png                 # брендовые иконки (пустые заглушки — заполнить)
custom_components/btc_pool_monitor/
  brand/icon.png, icon@2x.png    # иконки интеграции (заглушки)
  __init__.py config_flow.py const.py coordinator.py sensor.py
  manifest.json strings.json translations/{en,ru}.json
docs/index.html style.css icon.png   # лендинг (заглушки — заполнить)
screenshots/.gitkeep             # сюда 1.png, 2.png, 3.png для README
tests/__init__.py conftest.py test_api.py test_config_flow.py test_init.py  # каркас pytest
hacs.json  pytest.ini  requirements.txt  .gitignore  LICENSE  README.md
```

## Изменения
- **Удалено лишнее**: `.github/release-drafter.yml`, `.github/scripts/update_hacs_manifest.py`, `workflows/ci.yml`, `workflows/release-drafter.yml`, `PR_BODY.md`, закоммиченные артефакты публикации (`gh_payload.json`, `pr_publish_final.json`).
- **Добавлено**: `validate.yml` (hacs + hassfest как в kursometr), `pytest.ini` (`asyncio_mode=auto`), `requirements.txt` (`pytest-homeassistant-custom-component`), папки `brand/ docs/ screenshots/ tests/` и `custom_components/btc_pool_monitor/brand/` с пустыми файлами-заглушками (заполнит владелец).
- **hacs.json**: добавлен `homeassistant: 2024.6.0`.
- **manifest.json**: `codeowners @snitivan`, `integration_type: service`, `issue_tracker` — как в kursometr.
- **README.md**: шапка по образцу kursometr — скриншот сверху, кнопка-бейдж «Добавить в Home Assistant» (my.home-assistant.io redirect), дисклеймер про ИИ.
- **.gitignore**: приведён к виду kursometr (`__pycache__/ *.pyc .pytest_cache/ .venv/`).

## Пустые файлы для заполнения владельцем
`icon.png`, `brand/icon*.png`, `custom_components/btc_pool_monitor/brand/icon*.png`, `docs/*`, `screenshots/*.png`, тела тестов `tests/test_*.py`, `tests/conftest.py`.

## Testing
- py_compile всех модулей интеграции и tests/ — PASS
- JSON валидны: hacs.json, manifest.json, strings/en/ru; ключи strings==en, ru согласован
- git bundle verify — complete history; diff origin/main..pr/hacs-ready: 23 файла (+100/−517)

## Post-merge
1. Заполнить иконки/скриншоты/docs и тесты.
2. Тег v1.2.0 → регистрация репозитория в HACS Marketplace («Добавить по ссылке»).
