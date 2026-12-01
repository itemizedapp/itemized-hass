"""Integration lifecycle tests for itemized."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.itemized.api import ItemizedClient
from custom_components.itemized.coordinator import ItemizedCoordinator
from tests.helpers import BASE_URL, load_json_fixture, register_api_mocks

SENSOR_ENTITY_IDS = {
    "sensor.itemized_due_soon",
    "sensor.itemized_overdue",
    "sensor.itemized_shopping_list",
    "sensor.itemized_in_stock_items",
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
    assert runtime_data.integration.app_version == "2.4.1"
    assert runtime_data.coordinator.data is not None
    assert runtime_data.coordinator.data.in_stock_items_count == 12

    paths = [str(call[1]).removeprefix(BASE_URL) for call in aioclient_mock.mock_calls]
    assert paths == ["/api/integrations", "/api/summary"]

    assert SENSOR_ENTITY_IDS <= set(hass.states.async_entity_ids("sensor"))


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
    assert SENSOR_ENTITY_IDS <= set(hass.states.async_entity_ids("sensor"))

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    assert getattr(mock_config_entry, "runtime_data", None) is None
    for entity_id in SENSOR_ENTITY_IDS:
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
