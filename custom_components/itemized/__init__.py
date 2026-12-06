"""The itemized integration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    ItemizedApiError,
    ItemizedAuthError,
    ItemizedClient,
    ItemizedCompatibilityError,
    ItemizedConnectionError,
)
from .const import (
    CAPABILITY_EVENTS_STREAM,
    CAPABILITY_SHOPPING_LIST_READ,
    CONF_API_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    PLATFORMS,
)
from .coordinator import ItemizedCoordinator, ItemizedShoppingListCoordinator
from .events import ItemizedEventStream
from .models import IntegrationInfo
from .services import (
    async_register_services_for_entry,
    async_unregister_services_for_entry,
)

PLATFORMS_LIST: tuple[Platform, ...] = tuple(
    Platform(platform) for platform in PLATFORMS
)


@dataclass(slots=True)
class ItemizedRuntimeData:
    """Runtime data stored on an itemized config entry."""

    client: ItemizedClient
    coordinator: ItemizedCoordinator
    shopping_list_coordinator: ItemizedShoppingListCoordinator | None
    integration: IntegrationInfo
    event_stream: ItemizedEventStream | None = None


type ItemizedConfigEntry = ConfigEntry[ItemizedRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: ItemizedConfigEntry) -> bool:
    """Set up itemized from a config entry."""
    session = async_get_clientsession(
        hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, True)
    )
    client = ItemizedClient(
        entry.data[CONF_URL],
        entry.data[CONF_API_TOKEN],
        session,
    )

    try:
        integration = await client.async_get_integrations()
    except ItemizedAuthError as err:
        raise ConfigEntryAuthFailed("itemized authentication failed") from err
    except ItemizedConnectionError as err:
        raise ConfigEntryNotReady("Unable to connect to itemized") from err
    except ItemizedCompatibilityError:
        raise
    except ItemizedApiError as err:
        raise ConfigEntryNotReady("Unable to read itemized metadata") from err

    coordinator = ItemizedCoordinator(hass, entry, client, integration)
    await coordinator.async_config_entry_first_refresh()

    shopping_list_coordinator: ItemizedShoppingListCoordinator | None = None
    if integration.capabilities.get(CAPABILITY_SHOPPING_LIST_READ, False):
        shopping_list_coordinator = ItemizedShoppingListCoordinator(
            hass, entry, client, integration
        )
        await shopping_list_coordinator.async_config_entry_first_refresh()

    event_stream: ItemizedEventStream | None = None
    if integration.capabilities.get(CAPABILITY_EVENTS_STREAM, False):

        async def _handle_sse_events(_events: frozenset[str]) -> None:
            refreshes = [coordinator.async_request_refresh()]
            if shopping_list_coordinator is not None:
                refreshes.append(shopping_list_coordinator.async_request_refresh())
            await asyncio.gather(*refreshes)

        event_stream = ItemizedEventStream(
            hass,
            entry,
            base_url=entry.data[CONF_URL],
            api_token=entry.data[CONF_API_TOKEN],
            session=session,
            on_events=_handle_sse_events,
        )

    entry.runtime_data = ItemizedRuntimeData(
        client=client,
        coordinator=coordinator,
        shopping_list_coordinator=shopping_list_coordinator,
        integration=integration,
        event_stream=event_stream,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS_LIST)
    async_register_services_for_entry(hass, entry)
    if event_stream is not None:
        event_stream.start()

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ItemizedConfigEntry) -> bool:
    """Unload an itemized config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS_LIST)
    if unloaded:
        runtime_data: ItemizedRuntimeData | None = getattr(entry, "runtime_data", None)
        if runtime_data is not None and runtime_data.event_stream is not None:
            await runtime_data.event_stream.async_stop()
        async_unregister_services_for_entry(hass, entry)
        entry.runtime_data = None  # type: ignore[assignment]
    return unloaded


async def async_reload_entry(hass: HomeAssistant, entry: ItemizedConfigEntry) -> None:
    """Reload an itemized config entry after options change."""
    await hass.config_entries.async_reload(entry.entry_id)
