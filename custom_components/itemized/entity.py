"""Shared entity metadata for the itemized integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo

from .const import CONF_ADDON_SLUG, CONF_URL, DOMAIN
from .models import IntegrationInfo


def itemized_device_info(
    entry: ConfigEntry, integration: IntegrationInfo
) -> DeviceInfo:
    """Return shared device metadata for itemized entities."""
    addon_slug = entry.data.get(CONF_ADDON_SLUG)
    configuration_url = (
        f"homeassistant://app/{addon_slug}"
        if isinstance(addon_slug, str) and addon_slug
        else entry.data[CONF_URL]
    )
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="itemized",
        manufacturer="itemized",
        configuration_url=configuration_url,
        sw_version=integration.app_version,
    )
