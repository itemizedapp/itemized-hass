"""Diagnostics support for the itemized integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import ItemizedConfigEntry, ItemizedRuntimeData
from .const import CONF_API_TOKEN

TO_REDACT = {CONF_API_TOKEN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ItemizedConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for an itemized config entry with credentials redacted."""
    runtime_data: ItemizedRuntimeData | None = getattr(entry, "runtime_data", None)

    integration_info: dict[str, Any] | None = None
    coordinators: dict[str, Any] = {}
    events: dict[str, Any] = {
        "enabled": False,
        "connected": False,
        "last_event_type": None,
    }

    if runtime_data is not None:
        integration_info = {
            "api_version": runtime_data.integration.api_version,
            "app_version": runtime_data.integration.app_version,
            "capabilities": dict(runtime_data.integration.capabilities),
        }
        coordinators["summary"] = {
            "last_update_success": runtime_data.coordinator.last_update_success,
            "update_interval_seconds": (
                runtime_data.coordinator.update_interval.total_seconds()
                if runtime_data.coordinator.update_interval is not None
                else None
            ),
        }
        if runtime_data.shopping_list_coordinator is not None:
            sl_coord = runtime_data.shopping_list_coordinator
            coordinators["shopping_list"] = {
                "last_update_success": sl_coord.last_update_success,
                "update_interval_seconds": (
                    sl_coord.update_interval.total_seconds()
                    if sl_coord.update_interval is not None
                    else None
                ),
            }
        else:
            coordinators["shopping_list"] = None

        event_stream = getattr(runtime_data, "event_stream", None)
        if event_stream is not None:
            events = {
                "enabled": True,
                "connected": event_stream.connected,
                "last_event_type": event_stream.last_event_type,
            }

    return {
        "entry": {
            "title": entry.title,
            "unique_id": entry.unique_id,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "integration": integration_info,
        "coordinators": coordinators,
        "events": events,
    }
