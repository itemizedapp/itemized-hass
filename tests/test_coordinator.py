"""Tests for the itemized summary coordinator."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.itemized.api import ItemizedClient
from custom_components.itemized.const import (
    CONF_API_TOKEN,
    CONF_SCAN_INTERVAL,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from custom_components.itemized.coordinator import (
    ItemizedCoordinator,
    ItemizedShoppingListCoordinator,
    _scan_interval,
)
from custom_components.itemized.models import parse_integration_info
from tests.helpers import API_TOKEN, BASE_URL, load_json_fixture


def _entry(**options) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=BASE_URL,
        unique_id=BASE_URL,
        data={
            CONF_URL: BASE_URL,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: True,
        },
        options=options,
    )


def _coordinator(hass, entry) -> ItemizedCoordinator:
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))
    integration = parse_integration_info(load_json_fixture("integrations.json"))
    return ItemizedCoordinator(hass, entry, client, integration)


async def test_initial_and_scheduled_refresh(hass, aioclient_mock) -> None:
    """Initial and later refreshes use only the summary endpoint."""
    entry = _entry()
    entry.add_to_hass(hass)
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )
    coordinator = _coordinator(hass, entry)

    await coordinator.async_refresh()

    assert coordinator.last_update_success is True
    assert coordinator.data is not None
    assert coordinator.data.due_soon_count == 1
    assert coordinator.data.in_stock_items_count == 12
    assert coordinator.integration.app_version == "2.4.1"

    aioclient_mock.clear_requests()
    updated = load_json_fixture("summary.json")
    updated["counts"]["due_soon"] = 4
    aioclient_mock.get(f"{BASE_URL}/api/summary", json=updated)

    await coordinator.async_refresh()

    assert coordinator.data is not None
    assert coordinator.data.due_soon_count == 4
    assert all(
        str(call[1]).endswith("/api/summary") for call in aioclient_mock.mock_calls
    )
    assert aioclient_mock.call_count == 1


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, DEFAULT_SCAN_INTERVAL),
        ({CONF_SCAN_INTERVAL: 45}, 45),
        ({CONF_SCAN_INTERVAL: 3600}, 3600),
        ({CONF_SCAN_INTERVAL: 5}, DEFAULT_SCAN_INTERVAL),
        ({CONF_SCAN_INTERVAL: 99999}, DEFAULT_SCAN_INTERVAL),
        ({CONF_SCAN_INTERVAL: "invalid"}, DEFAULT_SCAN_INTERVAL),
    ],
)
def test_polling_interval(options, expected) -> None:
    """Options control the polling interval with a safe fallback."""
    entry = _entry(**options)
    assert _scan_interval(entry) == expected


async def test_revoked_token_raises_auth_failed(hass, aioclient_mock) -> None:
    """401 and 403 responses become ConfigEntryAuthFailed."""
    entry = _entry()
    entry.add_to_hass(hass)
    aioclient_mock.get(f"{BASE_URL}/api/summary", status=401)
    coordinator = _coordinator(hass, entry)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


@pytest.mark.parametrize(
    "exception",
    [aiohttp.ClientError("boom"), TimeoutError()],
)
async def test_connection_failure(hass, aioclient_mock, exception) -> None:
    """Connection failures become UpdateFailed."""
    entry = _entry()
    entry.add_to_hass(hass)
    aioclient_mock.get(f"{BASE_URL}/api/summary", exc=exception)
    coordinator = _coordinator(hass, entry)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_api_failure(hass, aioclient_mock) -> None:
    """Other API failures become UpdateFailed."""
    entry = _entry()
    entry.add_to_hass(hass)
    aioclient_mock.get(f"{BASE_URL}/api/summary", status=500)
    coordinator = _coordinator(hass, entry)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


def _shopping_coordinator(hass, entry) -> ItemizedShoppingListCoordinator:
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))
    integration = parse_integration_info(load_json_fixture("integrations.json"))
    return ItemizedShoppingListCoordinator(hass, entry, client, integration)


async def test_shopping_list_refresh(hass, aioclient_mock) -> None:
    """Shopping-list refreshes use only the shopping-list endpoint."""
    entry = _entry(**{CONF_SCAN_INTERVAL: 60})
    entry.add_to_hass(hass)
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    coordinator = _shopping_coordinator(hass, entry)

    await coordinator.async_refresh()

    assert coordinator.last_update_success is True
    assert coordinator.update_interval is not None
    assert coordinator.update_interval.total_seconds() == 60
    assert coordinator.data is not None
    assert [item.name for item in coordinator.data] == ["Eggs", "Butter"]
    assert str(aioclient_mock.mock_calls[0][1]) == f"{BASE_URL}/api/shopping-list"


async def test_shopping_list_revoked_token(hass, aioclient_mock) -> None:
    """401 responses become ConfigEntryAuthFailed for the shopping list."""
    entry = _entry()
    entry.add_to_hass(hass)
    aioclient_mock.get(f"{BASE_URL}/api/shopping-list", status=401)
    coordinator = _shopping_coordinator(hass, entry)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


@pytest.mark.parametrize(
    "exception",
    [aiohttp.ClientError("boom"), TimeoutError()],
)
async def test_shopping_list_connection_failure(
    hass, aioclient_mock, exception
) -> None:
    """Connection failures become UpdateFailed for the shopping list."""
    entry = _entry()
    entry.add_to_hass(hass)
    aioclient_mock.get(f"{BASE_URL}/api/shopping-list", exc=exception)
    coordinator = _shopping_coordinator(hass, entry)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_shopping_list_api_failure(hass, aioclient_mock) -> None:
    """Other API failures become UpdateFailed for the shopping list."""
    entry = _entry()
    entry.add_to_hass(hass)
    aioclient_mock.get(f"{BASE_URL}/api/shopping-list", status=500)
    coordinator = _shopping_coordinator(hass, entry)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
