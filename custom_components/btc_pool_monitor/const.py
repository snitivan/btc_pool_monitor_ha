"""Constants for the BTC Pool Monitor integration."""
DOMAIN = "btc_pool_monitor"

# Config keys
CONF_ACCESS_KEY = "access_key"
CONF_PUID = "puid"
CONF_LOCATION_NAME = "location_name"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_USD_RUB_SENSOR = "usd_rub_sensor"
CONF_FETCH_RATE = "fetch_rate"

# Prefix for the access key stored in HA secrets (secrets.yaml).
# Full secret name: f"{SECRET_PREFIX}{entry_id}"
SECRET_PREFIX = "btc_pool_monitor_"

DEFAULT_USD_RUB_SENSOR = "sensor.cbr_usd_rate"

# Legacy domain — used only for entity-registry cleanup during migration.
LEGACY_DOMAINS = ("btc_ha",)

# CoinGecko cache: free tier allows ~10-30 req/min, so we share one cached
# rate across all config entries and refresh it at most once per TTL.
COINGECKO_CACHE_TTL = 900  # 15 minutes

# Unit for bitcoin amounts (HA core has no BTC currency constant)
CURRENCY_BTC = "BTC"

# CloverPool отвечает HTTP 200 даже при ошибке: реальный сигнал — err_no != 0
# в JSON-конверте. 10020 = watcher link (access key) удалён или истёк.
AUTH_ERR_NOS = {10020}

# API Endpoints (CloverPool)
BASE_URL = "https://pool.api.cloverpool.com/v1"
WORKER_STATS_URL = f"{BASE_URL}/worker/full-stats"
EARN_STATS_URL = f"{BASE_URL}/account/earn-stats"

# CoinGecko API (BTC/USD rate)
COINGECKO_URL = "https://api.coingecko.com/api/v3/simple/price"

# Defaults
DEFAULT_SCAN_INTERVAL = 300  # 5 minutes