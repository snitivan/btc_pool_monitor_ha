"""Constants for the BTC Pool Monitor integration."""
DOMAIN = "btc_pool_monitor"

# Config keys
CONF_ACCESS_KEY = "access_key"
CONF_PUID = "puid"
CONF_LOCATION_NAME = "location_name"
CONF_SCAN_INTERVAL = "scan_interval"

# API Endpoints
BASE_URL = "https://pool.api.cloverpool.com/v1"
WORKER_STATS_URL = f"{BASE_URL}/worker/full-stats"
EARN_STATS_URL = f"{BASE_URL}/account/earn-stats"

# Defaults
DEFAULT_SCAN_INTERVAL = 300  # 5 minutes