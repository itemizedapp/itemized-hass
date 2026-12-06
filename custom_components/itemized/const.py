"""Constants for the itemized integration."""

from typing import Final

DOMAIN: Final = "itemized"

CONF_URL: Final = "url"
CONF_API_TOKEN: Final = "api_token"
CONF_VERIFY_SSL: Final = "verify_ssl"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_DEFAULT_CATEGORY_ID: Final = "default_category_id"
CONF_DEFAULT_LOCATION_ID: Final = "default_location_id"
CONF_ADDON_SLUG: Final = "addon_slug"

DEFAULT_SCAN_INTERVAL: Final = 300
MIN_SCAN_INTERVAL: Final = 30
MAX_SCAN_INTERVAL: Final = 3600

API_VERSION: Final = "1"
REQUIRED_CAPABILITIES: Final[tuple[str, ...]] = (
    "summary.read",
    "summary.next_item_id",
)

CAPABILITY_ITEMS_LIST: Final = "items.list"
CAPABILITY_PRODUCTS_RESOLVE: Final = "products.resolve"
CAPABILITY_SHOPPING_LIST_READ: Final = "shopping_list.read"
CAPABILITY_SHOPPING_LIST_CHECK: Final = "shopping_list.check"
CAPABILITY_SHOPPING_LIST_ADD: Final = "shopping_list.add"
CAPABILITY_SHOPPING_LIST_REMOVE: Final = "shopping_list.remove"
CAPABILITY_EVENTS_STREAM: Final = "events.stream"

REQUEST_TIMEOUT: Final = 30

PLATFORMS: Final = ["sensor", "calendar", "todo"]
