"""Shared entity metadata for the itemized integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo

from .const import CONF_URL, DOMAIN
from .models import IntegrationInfo


def itemized_device_info(
    entry: ConfigEntry, integration: IntegrationInfo
) -> DeviceInfo:
    """Return shared device metadata for itemized entities."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="itemized",
        manufacturer="itemized",
        configuration_url=entry.data[CONF_URL],
        sw_version=integration.app_version,
    )
