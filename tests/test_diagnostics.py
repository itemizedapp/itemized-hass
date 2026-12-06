"""Tests for itemized config entry diagnostics."""

from __future__ import annotations

import json

from homeassistant.components.diagnostics import REDACTED
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.itemized.const import (
    CONF_ADDON_SLUG,
    CONF_API_TOKEN,
    CONF_SCAN_INTERVAL,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from custom_components.itemized.diagnostics import async_get_config_entry_diagnostics
from tests.helpers import API_TOKEN, BASE_URL, register_api_mocks


async def test_diagnostics_redacts_api_token_and_exposes_metadata(
    hass, aioclient_mock
) -> None:
    """Diagnostics redact api_token and report integration and coordinator status."""
    app_url = "http://727c692a-itemized:8080"
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Itemized",
        unique_id=app_url,
        data={
            CONF_URL: app_url,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: False,
            CONF_ADDON_SLUG: "727c692a_itemized",
        },
        options={CONF_SCAN_INTERVAL: 120},
    )
    register_api_mocks(aioclient_mock, base_url=app_url)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    payload = await async_get_config_entry_diagnostics(hass, entry)
    serialized = json.dumps(payload)

    assert API_TOKEN not in serialized
    assert payload["entry"]["data"][CONF_API_TOKEN] == REDACTED
    assert payload["entry"]["data"][CONF_URL] == app_url
    assert payload["entry"]["data"][CONF_ADDON_SLUG] == "727c692a_itemized"
    assert payload["entry"]["options"] == {CONF_SCAN_INTERVAL: 120}
    assert payload["integration"]["api_version"] == "1"
    assert payload["integration"]["app_version"] == "2.4.1"
    assert payload["integration"]["capabilities"]["summary.read"] is True
    assert payload["coordinators"]["summary"]["last_update_success"] is True
    assert payload["coordinators"]["shopping_list"]["last_update_success"] is True
    assert payload["events"] == {
        "enabled": False,
        "connected": False,
        "last_event_type": None,
    }


async def test_diagnostics_for_external_entry(hass, setup_entry) -> None:
    """External entry diagnostics include normalized URL and redacted token."""
    payload = await async_get_config_entry_diagnostics(hass, setup_entry)
    assert API_TOKEN not in json.dumps(payload)
    assert payload["entry"]["data"][CONF_API_TOKEN] == REDACTED
    assert payload["entry"]["data"][CONF_URL] == BASE_URL
