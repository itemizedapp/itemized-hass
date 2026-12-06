"""Asynchronous client for the itemized API."""

from __future__ import annotations

from collections.abc import Mapping
from json import JSONDecodeError
from typing import Any
from urllib.parse import urlencode, urlsplit

import aiohttp

from .const import API_VERSION, REQUEST_TIMEOUT, REQUIRED_CAPABILITIES
from .models import (
    IntegrationInfo,
    ItemizedAddItemsResult,
    ItemizedCategory,
    ItemizedConsumeResult,
    ItemizedData,
    ItemizedItem,
    ItemizedLocation,
    ItemizedPairingPollResult,
    ItemizedPairingSession,
    ItemizedPrintResult,
    ItemizedProductDetails,
    ItemizedResolveResult,
    ItemizedShoppingListItem,
    ItemizedShoppingListRemoval,
    parse_add_items_result,
    parse_categories,
    parse_consume_result,
    parse_integration_info,
    parse_item_response,
    parse_items,
    parse_locations,
    parse_pairing_poll,
    parse_pairing_session,
    parse_print_result,
    parse_product_details,
    parse_resolve_result,
    parse_shopping_list,
    parse_shopping_list_item_response,
    parse_shopping_list_removal,
    parse_summary,
)


class ItemizedError(Exception):
    """Base class for itemized client errors."""


class ItemizedAuthError(ItemizedError):
    """Raised when the server rejects the configured token."""


class ItemizedConnectionError(ItemizedError):
    """Raised when the server cannot be reached."""


class ItemizedCompatibilityError(ItemizedError):
    """Raised when the server does not satisfy the integration contract."""


class ItemizedApiError(ItemizedError):
    """Raised for other API or response payload failures."""


class ItemizedValidationError(ItemizedApiError):
    """Raised when the server rejects a mutation as invalid."""


class ItemizedNotFoundError(ItemizedApiError):
    """Raised when the server reports that a requested resource is missing."""


def normalize_base_url(url: str) -> str:
    """Normalize a user-supplied itemized base URL."""
    if not isinstance(url, str):
        raise ValueError("URL must be a string")

    normalized = url.strip().rstrip("/")
    if not normalized:
        raise ValueError("URL must not be empty")

    parsed = urlsplit(normalized)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError("URL must use HTTP or HTTPS")
    if not parsed.netloc or not parsed.hostname:
        raise ValueError("URL must include a network host")

    return normalized


def is_ingress_or_app_url(url: str) -> bool:
    """Return True if a URL points to a Home Assistant Ingress or App panel path."""
    path = urlsplit(url.strip()).path.lower().rstrip("/")
    return (
        path == "/api/hassio_ingress"
        or "/api/hassio_ingress/" in f"{path}/"
        or path == "/app"
        or path.startswith("/app/")
    )


class ItemizedClient:
    """Client for the itemized API v1 endpoints."""

    def __init__(
        self,
        base_url: str,
        api_token: str = "",
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        """Initialize the client with a normalized URL and shared session."""
        if session is None:
            raise ValueError("session must be provided")
        self._base_url = normalize_base_url(base_url)
        self._api_token = api_token
        self._session = session

    @property
    def base_url(self) -> str:
        """Return the normalized base URL."""
        return self._base_url

    async def _async_request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        authenticated: bool = True,
    ) -> Any:
        """Perform a request and decode JSON."""
        url = f"{self._base_url}{path}"
        headers = {
            "Accept": "application/json",
        }
        if authenticated:
            headers["Authorization"] = f"Bearer {self._api_token}"
        request_kwargs: dict[str, Any] = {}
        if json_body is not None:
            request_kwargs["json"] = dict(json_body)

        try:
            async with self._session.request(
                method,
                url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
                **request_kwargs,
            ) as response:
                if response.status in (401, 403):
                    raise ItemizedAuthError(
                        f"itemized rejected the API token ({response.status})"
                    )
                if response.status == 422:
                    raise ItemizedValidationError(await _validation_message(response))
                if response.status == 404:
                    raise ItemizedNotFoundError("itemized returned HTTP 404")
                if not 200 <= response.status < 300:
                    raise ItemizedApiError(f"itemized returned HTTP {response.status}")
                try:
                    return await response.json(content_type=None)
                except (
                    aiohttp.ContentTypeError,
                    JSONDecodeError,
                    ValueError,
                    UnicodeDecodeError,
                ) as err:
                    raise ItemizedApiError("itemized returned invalid JSON") from err
        except (TimeoutError, aiohttp.ClientError) as err:
            raise ItemizedConnectionError(
                "Unable to connect to the itemized server"
            ) from err

    async def async_get_integrations(self) -> IntegrationInfo:
        """Validate and return itemized integration metadata."""
        payload = await self._async_request("GET", "/api/integrations")

        try:
            info = parse_integration_info(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedCompatibilityError(
                "itemized returned invalid integration metadata"
            ) from err

        if info.api_version != API_VERSION:
            raise ItemizedCompatibilityError(
                f"Unsupported itemized API version: {info.api_version}"
            )

        missing = [
            capability
            for capability in REQUIRED_CAPABILITIES
            if not info.capabilities.get(capability, False)
        ]
        if missing:
            raise ItemizedCompatibilityError(
                "itemized is missing required capabilities: " + ", ".join(missing)
            )

        return info

    async def async_get_summary(self) -> ItemizedData:
        """Return the current itemized inventory summary."""
        payload = await self._async_request("GET", "/api/summary")
        try:
            return parse_summary(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid summary payload"
            ) from err

    async def async_get_categories(self) -> tuple[ItemizedCategory, ...]:
        """Return itemized categories."""
        payload = await self._async_request("GET", "/api/categories")
        try:
            return parse_categories(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid categories payload"
            ) from err

    async def async_get_locations(self) -> tuple[ItemizedLocation, ...]:
        """Return itemized locations."""
        payload = await self._async_request("GET", "/api/locations")
        try:
            return parse_locations(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid locations payload"
            ) from err

    async def async_get_items(
        self,
        status: str = "in_stock",
        due_after: str | None = None,
        due_before: str | None = None,
        product_id: int | None = None,
    ) -> tuple[ItemizedItem, ...]:
        """Return items filtered by status, product, and inclusive due-date bounds."""
        params: dict[str, str] = {"status": status}
        if due_after is not None:
            params["due_after"] = due_after
        if due_before is not None:
            params["due_before"] = due_before
        if product_id is not None:
            params["product_id"] = str(product_id)

        payload = await self._async_request("GET", f"/api/items?{urlencode(params)}")
        try:
            return parse_items(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid items payload"
            ) from err

    async def async_resolve_product(
        self, query: str, limit: int = 10
    ) -> ItemizedResolveResult:
        """Resolve a product name into ranked candidates."""
        params = urlencode({"q": query, "limit": limit})
        payload = await self._async_request("GET", f"/api/resolve?{params}")
        try:
            return parse_resolve_result(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid resolve payload"
            ) from err

    async def async_get_product(self, product_id: int) -> ItemizedProductDetails:
        """Return direct product state for an action target."""
        payload = await self._async_request("GET", f"/api/products/{product_id}")
        try:
            return parse_product_details(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid product payload"
            ) from err

    async def async_get_shopping_list(
        self,
    ) -> tuple[ItemizedShoppingListItem, ...]:
        """Return the itemized shopping list."""
        payload = await self._async_request("GET", "/api/shopping-list")
        try:
            return parse_shopping_list(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid shopping list payload"
            ) from err

    async def async_set_shopping_list_checked(
        self,
        product_id: int,
        checked: bool,
    ) -> ItemizedShoppingListItem:
        """Set the checked state of a shopping-list product."""
        payload = await self._async_request(
            "PUT",
            f"/api/shopping-list/{product_id}",
            json_body={"checked": checked},
        )
        try:
            return parse_shopping_list_item_response(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid shopping list item payload"
            ) from err

    async def async_add_shopping_list_item(
        self,
        name: str,
        category_id: int | None = None,
        default_location_id: int | None = None,
    ) -> ItemizedShoppingListItem:
        """Add a product to the shopping list by name."""
        body: dict[str, Any] = {"name": name.strip()}
        if category_id is not None:
            body["category_id"] = category_id
        if default_location_id is not None:
            body["default_location_id"] = default_location_id

        payload = await self._async_request(
            "POST",
            "/api/shopping-list",
            json_body=body,
        )
        try:
            return parse_shopping_list_item_response(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid shopping list item payload"
            ) from err

    async def async_pin_shopping_list_product(
        self, product_id: int
    ) -> ItemizedShoppingListItem:
        """Pin an existing product to the shopping list by ID."""
        payload = await self._async_request(
            "POST",
            "/api/shopping-list",
            json_body={"product_id": product_id},
        )
        try:
            return parse_shopping_list_item_response(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid shopping list item payload"
            ) from err

    async def async_delete_shopping_list_item(
        self, product_id: int
    ) -> ItemizedShoppingListRemoval:
        """Remove a product from the shopping list and report its state."""
        payload = await self._async_request(
            "DELETE", f"/api/shopping-list/{product_id}"
        )
        try:
            return parse_shopping_list_removal(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid shopping list removal payload"
            ) from err

    async def async_consume_item(self, item_id: int) -> ItemizedConsumeResult:
        """Consume one inventory item."""
        payload = await self._async_request("POST", f"/api/items/{item_id}/consume")
        try:
            return parse_consume_result(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid consume payload"
            ) from err

    async def async_add_item(
        self,
        product_id: int,
        quantity: int = 1,
        location_id: int | None = None,
        purchased_on_date: str | None = None,
        due_on_date: str | None = None,
        notes: str | None = None,
    ) -> ItemizedAddItemsResult:
        """Create stock for an existing product."""
        body: dict[str, Any] = {"product_id": product_id, "quantity": quantity}
        if location_id is not None:
            body["location_id"] = location_id
        if purchased_on_date is not None:
            body["purchased_on_date"] = purchased_on_date
        if due_on_date is not None:
            body["due_on_date"] = due_on_date
        if notes is not None:
            body["notes"] = notes

        payload = await self._async_request("POST", "/api/items", json_body=body)
        try:
            return parse_add_items_result(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid add items payload"
            ) from err

    async def async_print_product_label(self, product_id: int) -> ItemizedPrintResult:
        """Print a label for a product."""
        payload = await self._async_request(
            "POST", f"/api/products/{product_id}/print-label"
        )
        try:
            return parse_print_result(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid print payload"
            ) from err

    async def async_print_item_label(self, item_id: int) -> ItemizedPrintResult:
        """Print a label for one inventory item."""
        payload = await self._async_request("POST", f"/api/items/{item_id}/print-label")
        try:
            return parse_print_result(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid print payload"
            ) from err

    async def async_start_pairing(
        self, client_name: str = "Home Assistant"
    ) -> ItemizedPairingSession:
        """Start a browser-mediated pairing session."""
        payload = await self._async_request(
            "POST",
            "/api/auth/pairing",
            json_body={"client_name": client_name},
            authenticated=False,
        )
        try:
            return parse_pairing_session(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid pairing session payload"
            ) from err

    async def async_poll_pairing(self, poll_secret: str) -> ItemizedPairingPollResult:
        """Poll a browser-mediated pairing session for approval."""
        payload = await self._async_request(
            "POST",
            "/api/auth/pairing/poll",
            json_body={"poll_secret": poll_secret},
            authenticated=False,
        )
        try:
            return parse_pairing_poll(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid pairing poll payload"
            ) from err

    async def async_patch_item_due_date(
        self, item_id: int, due_on_date: str
    ) -> ItemizedItem:
        """Update an inventory item's due date."""
        payload = await self._async_request(
            "PATCH",
            f"/api/items/{item_id}",
            json_body={"due_on_date": due_on_date},
        )
        try:
            return parse_item_response(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid item update payload"
            ) from err


async def _validation_message(response: aiohttp.ClientResponse) -> str:
    """Extract an actionable validation message from a 422 response."""
    fallback = "itemized rejected the request as invalid"
    try:
        payload = await response.json(content_type=None)
    except (
        aiohttp.ContentTypeError,
        JSONDecodeError,
        ValueError,
        UnicodeDecodeError,
    ):
        return fallback

    if isinstance(payload, Mapping):
        error = payload.get("error")
        if isinstance(error, str) and error.strip():
            return error.strip()
    return fallback
