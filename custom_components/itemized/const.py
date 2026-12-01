"""Constants for the itemized integration."""

from typing import Final

DOMAIN: Final = "itemized"

CONF_URL: Final = "url"
CONF_API_TOKEN: Final = "api_token"
CONF_VERIFY_SSL: Final = "verify_ssl"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_DEFAULT_CATEGORY_ID: Final = "default_category_id"
CONF_DEFAULT_LOCATION_ID: Final = "default_location_id"

DEFAULT_SCAN_INTERVAL: Final = 300
MIN_SCAN_INTERVAL: Final = 30
MAX_SCAN_INTERVAL: Final = 3600

API_VERSION: Final = "1"
REQUIRED_CAPABILITIES: Final[tuple[str, ...]] = (
    "summary.read",
    "summary.next_item_id",
)

REQUEST_TIMEOUT: Final = 30

PLATFORMS: Final = ["sensor"]
