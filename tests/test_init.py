"""Integration lifecycle tests for itemized."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.itemized.services as services_module
from custom_components.itemized import async_unload_entry
from custom_components.itemized.api import ItemizedClient
from custom_components.itemized.const import (
    CONF_ADDON_SLUG,
    CONF_API_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from custom_components.itemized.coordinator import (
    ItemizedCoordinator,
    ItemizedShoppingListCoordinator,
)
from custom_components.itemized.services import SERVICES
from tests.helpers import (
    API_TOKEN,
    BASE_URL,
    load_json_fixture,
    register_api_mocks,
)

SENSOR_ENTITY_IDS = {
    "sensor.itemized_due_soon",
    "sensor.itemized_overdue",
    "sensor.itemized_shopping_list",
    "sensor.itemized_in_stock_items",
}

ALL_ENTITY_IDS = SENSOR_ENTITY_IDS | {
    "calendar.itemized_expirations",
    "todo.itemized_shopping_list",
}


async def test_setup_success_and_runtime_data(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Successful setup stores the client and coordinator in runtime data."""
    register_api_mocks(aioclient_mock)
    mock_config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    runtime_data = mock_config_entry.runtime_data
    assert isinstance(runtime_data.client, ItemizedClient)
    assert isinstance(runtime_data.coordinator, ItemizedCoordinator)
    assert isinstance(
        runtime_data.shopping_list_coordinator, ItemizedShoppingListCoordinator
    )
    assert runtime_data.integration.app_version == "2.4.1"
    assert runtime_data.coordinator.data is not None
    assert runtime_data.coordinator.data.in_stock_items_count == 12
    assert runtime_data.shopping_list_coordinator.data is not None
    assert [item.name for item in runtime_data.shopping_list_coordinator.data] == [
        "Eggs",
        "Butter",
    ]

    paths = [str(call[1]).removeprefix(BASE_URL) for call in aioclient_mock.mock_calls]
    assert paths == ["/api/integrations", "/api/summary", "/api/shopping-list"]

    assert SENSOR_ENTITY_IDS <= set(hass.states.async_entity_ids("sensor"))
    assert "calendar.itemized_expirations" in hass.states.async_entity_ids("calendar")
    assert "todo.itemized_shopping_list" in hass.states.async_entity_ids("todo")


async def test_setup_auth_failure_starts_reauth(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """An authentication failure during setup marks the entry failed."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=401)
    mock_config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR


async def test_setup_connection_failure_is_retried(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """A connection failure during setup requests a retry."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", exc=TimeoutError())
    mock_config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_api_failure_is_retried(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Other metadata API failures during setup request a retry."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=500)
    mock_config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_incompatible_server_is_permanent(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """An incompatible server is a permanent setup error."""
    payload = load_json_fixture("integrations.json")
    payload["api_version"] = "2"
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)
    mock_config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR


async def test_first_refresh_failure_is_retried(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """A summary failure on first refresh requests a retry."""
    aioclient_mock.get(
        f"{BASE_URL}/api/integrations",
        json=load_json_fixture("integrations.json"),
    )
    aioclient_mock.get(f"{BASE_URL}/api/summary", status=500)
    mock_config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload_cleans_runtime_and_entities(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Unloading releases runtime data and removes platform entities."""
    register_api_mocks(aioclient_mock)
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert ALL_ENTITY_IDS <= set(hass.states.async_entity_ids())

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    assert getattr(mock_config_entry, "runtime_data", None) is None
    for entity_id in ALL_ENTITY_IDS:
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == "unavailable"


async def test_shared_session_is_used(hass, aioclient_mock, mock_config_entry) -> None:
    """The client uses Home Assistant's shared aiohttp session."""
    register_api_mocks(aioclient_mock)
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.runtime_data.client._session is async_get_clientsession(
        hass, verify_ssl=True
    )


async def test_setup_without_shopping_list_capability(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """A server without shopping-list reads gets no shopping-list coordinator."""
    integrations = load_json_fixture("integrations.json")
    integrations["capabilities"]["shopping_list.read"] = False
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=integrations)
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )
    mock_config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_config_entry.runtime_data.shopping_list_coordinator is None
    assert "todo.itemized_shopping_list" not in hass.states.async_entity_ids("todo")
    assert "calendar.itemized_expirations" in hass.states.async_entity_ids("calendar")
    paths = [str(call[1]).removeprefix(BASE_URL) for call in aioclient_mock.mock_calls]
    assert paths == ["/api/integrations", "/api/summary"]


async def test_setup_without_resolve_capability(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """A server without products.resolve still loads existing platforms."""
    integrations = load_json_fixture("integrations.json")
    integrations["capabilities"]["products.resolve"] = False
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=integrations)
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    mock_config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert (
        mock_config_entry.runtime_data.integration.capabilities["products.resolve"]
        is False
    )
    assert "calendar.itemized_expirations" in hass.states.async_entity_ids("calendar")
    assert "todo.itemized_shopping_list" in hass.states.async_entity_ids("todo")
    assert SENSOR_ENTITY_IDS <= set(hass.states.async_entity_ids("sensor"))
    paths = [str(call[1]).removeprefix(BASE_URL) for call in aioclient_mock.mock_calls]
    assert paths == ["/api/integrations", "/api/summary", "/api/shopping-list"]
    assert not any(path.startswith("/api/resolve") for path in paths)


def _second_entry() -> MockConfigEntry:
    """Return a second itemized entry for the same test server."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"{BASE_URL} second",
        unique_id=f"{BASE_URL}#second",
        data={
            CONF_URL: BASE_URL,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: True,
        },
    )


async def _setup_extra_entry(hass, aioclient_mock, entry) -> None:
    """Register mocks and set up another itemized entry."""
    register_api_mocks(aioclient_mock)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_services_register_once_for_multiple_entries(
    hass, aioclient_mock, mock_config_entry, monkeypatch
) -> None:
    """All five actions register once when the first entry is set up."""
    calls: list[int] = []
    original = services_module._async_register_services

    def counting_register(hass) -> None:
        calls.append(1)
        original(hass)

    monkeypatch.setattr(services_module, "_async_register_services", counting_register)
    await _setup_extra_entry(hass, aioclient_mock, mock_config_entry)
    await _setup_extra_entry(hass, aioclient_mock, _second_entry())

    assert len(calls) == 1
    assert set(SERVICES) <= hass.services.async_services()[DOMAIN].keys()
    assert hass.data[DOMAIN] == {
        entry.entry_id
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    }


async def test_services_remain_until_last_entry_unloads(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Actions survive a partial unload and are removed after the last one."""
    second = _second_entry()
    await _setup_extra_entry(hass, aioclient_mock, mock_config_entry)
    await _setup_extra_entry(hass, aioclient_mock, second)

    assert await hass.config_entries.async_unload(second.entry_id)
    await hass.async_block_till_done()

    assert set(SERVICES) <= hass.services.async_services()[DOMAIN].keys()
    assert hass.data[DOMAIN] == {mock_config_entry.entry_id}

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    for service in SERVICES:
        assert not hass.services.has_service(DOMAIN, service)
    assert DOMAIN not in hass.data


async def test_failed_unload_preserves_service_registration(
    hass, aioclient_mock, mock_config_entry, monkeypatch
) -> None:
    """A failed platform unload keeps tracked entries and actions intact."""
    await _setup_extra_entry(hass, aioclient_mock, mock_config_entry)
    monkeypatch.setattr(
        hass.config_entries,
        "async_unload_platforms",
        AsyncMock(return_value=False),
    )

    assert await async_unload_entry(hass, mock_config_entry) is False

    assert mock_config_entry.entry_id in hass.data[DOMAIN]
    for service in SERVICES:
        assert hass.services.has_service(DOMAIN, service)


async def test_reload_restores_actions(hass, aioclient_mock, mock_config_entry) -> None:
    """Reloading the only entry leaves the actions available afterward."""
    await _setup_extra_entry(hass, aioclient_mock, mock_config_entry)

    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    for service in SERVICES:
        assert hass.services.has_service(DOMAIN, service)
    assert hass.data[DOMAIN] == {mock_config_entry.entry_id}


async def test_device_configuration_url_external_and_local_app(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Device configuration_url uses homeassistant://app/<slug> when slug is set."""
    register_api_mocks(aioclient_mock)
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    dev_reg = dr.async_get(hass)
    ext_device = dev_reg.async_get_device(
        identifiers={(DOMAIN, mock_config_entry.entry_id)}
    )
    assert ext_device is not None
    assert ext_device.configuration_url == BASE_URL

    app_url = "http://727c692a-itemized:8080"
    app_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Itemized",
        unique_id=app_url,
        data={
            CONF_URL: app_url,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: False,
            CONF_ADDON_SLUG: "727c692a_itemized",
        },
    )
    register_api_mocks(aioclient_mock, base_url=app_url)
    app_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(app_entry.entry_id)
    await hass.async_block_till_done()

    app_device = dev_reg.async_get_device(identifiers={(DOMAIN, app_entry.entry_id)})
    assert app_device is not None
    assert app_device.configuration_url == "homeassistant://app/727c692a_itemized"
