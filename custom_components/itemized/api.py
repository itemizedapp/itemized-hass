"""Asynchronous client for the itemized API."""

from __future__ import annotations

from json import JSONDecodeError
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from .const import API_VERSION, REQUEST_TIMEOUT, REQUIRED_CAPABILITIES
from .models import (
    IntegrationInfo,
    ItemizedCategory,
    ItemizedData,
    ItemizedLocation,
    parse_categories,
    parse_integration_info,
    parse_locations,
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


class ItemizedClient:
    """Client for the read-only itemized API v1 endpoints."""

    def __init__(
        self,
        base_url: str,
        api_token: str,
        session: aiohttp.ClientSession,
    ) -> None:
        """Initialize the client with a normalized URL and shared session."""
        self._base_url = normalize_base_url(base_url)
        self._api_token = api_token
        self._session = session

    @property
    def base_url(self) -> str:
        """Return the normalized base URL."""
        return self._base_url

    async def _async_request(self, path: str) -> Any:
        """Perform an authenticated GET request and decode JSON."""
        url = f"{self._base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._api_token}",
            "Accept": "application/json",
        }

        try:
            async with self._session.get(
                url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as response:
                if response.status in (401, 403):
                    raise ItemizedAuthError(
                        f"itemized rejected the API token ({response.status})"
                    )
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
        payload = await self._async_request("/api/integrations")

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
        payload = await self._async_request("/api/summary")
        try:
            return parse_summary(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid summary payload"
            ) from err

    async def async_get_categories(self) -> tuple[ItemizedCategory, ...]:
        """Return itemized categories."""
        payload = await self._async_request("/api/categories")
        try:
            return parse_categories(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid categories payload"
            ) from err

    async def async_get_locations(self) -> tuple[ItemizedLocation, ...]:
        """Return itemized locations."""
        payload = await self._async_request("/api/locations")
        try:
            return parse_locations(payload)
        except (TypeError, ValueError) as err:
            raise ItemizedApiError(
                "itemized returned an invalid locations payload"
            ) from err
