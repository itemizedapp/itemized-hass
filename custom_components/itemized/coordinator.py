"""Data update coordinator for the itemized integration."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    ItemizedApiError,
    ItemizedAuthError,
    ItemizedClient,
    ItemizedCompatibilityError,
    ItemizedConnectionError,
)
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .models import IntegrationInfo, ItemizedData, ItemizedShoppingListItem

_LOGGER = logging.getLogger(__name__)


class ItemizedCoordinator(DataUpdateCoordinator[ItemizedData]):
    """Poll itemized summary data for one server."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: ItemizedClient,
        integration: IntegrationInfo,
    ) -> None:
        """Initialize the coordinator."""
        self.entry = entry
        self.client = client
        self.integration = integration

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.entry_id}",
            update_interval=timedelta(seconds=_scan_interval(entry)),
        )

    async def _async_update_data(self) -> ItemizedData:
        """Fetch summary data from the itemized server."""
        try:
            return await self.client.async_get_summary()
        except ItemizedAuthError as err:
            raise ConfigEntryAuthFailed("itemized authentication failed") from err
        except (
            ItemizedConnectionError,
            ItemizedApiError,
            ItemizedCompatibilityError,
        ) as err:
            raise UpdateFailed(f"Unable to update itemized summary: {err}") from err


class ItemizedShoppingListCoordinator(
    DataUpdateCoordinator[tuple[ItemizedShoppingListItem, ...]]
):
    """Poll the itemized shopping list for one server."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: ItemizedClient,
        integration: IntegrationInfo,
    ) -> None:
        """Initialize the shopping-list coordinator."""
        self.entry = entry
        self.client = client
        self.integration = integration

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} shopping list {entry.entry_id}",
            update_interval=timedelta(seconds=_scan_interval(entry)),
        )

    async def _async_update_data(self) -> tuple[ItemizedShoppingListItem, ...]:
        """Fetch shopping-list data from the itemized server."""
        try:
            return await self.client.async_get_shopping_list()
        except ItemizedAuthError as err:
            raise ConfigEntryAuthFailed("itemized authentication failed") from err
        except (
            ItemizedConnectionError,
            ItemizedApiError,
            ItemizedCompatibilityError,
        ) as err:
            raise UpdateFailed(
                f"Unable to update itemized shopping list: {err}"
            ) from err


def _scan_interval(entry: ConfigEntry) -> int:
    """Return a validated polling interval from the entry options."""
    try:
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    except (TypeError, ValueError):
        return DEFAULT_SCAN_INTERVAL

    if not MIN_SCAN_INTERVAL <= interval <= MAX_SCAN_INTERVAL:
        return DEFAULT_SCAN_INTERVAL
    return interval
