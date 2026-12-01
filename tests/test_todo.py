"""Tests for the itemized shopping-list todo entity."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.const import Platform
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_component import DATA_INSTANCES
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.itemized.api import ItemizedClient
from custom_components.itemized.const import (
    CAPABILITY_SHOPPING_LIST_ADD,
    CAPABILITY_SHOPPING_LIST_CHECK,
    CAPABILITY_SHOPPING_LIST_REMOVE,
    CONF_API_TOKEN,
    CONF_DEFAULT_CATEGORY_ID,
    CONF_DEFAULT_LOCATION_ID,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from custom_components.itemized.coordinator import (
    ItemizedCoordinator,
    ItemizedShoppingListCoordinator,
)
from custom_components.itemized.models import (
    parse_integration_info,
    parse_shopping_list,
    parse_summary,
)
from custom_components.itemized.todo import ItemizedShoppingListTodoEntity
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


def _todo_entity(hass) -> TodoListEntity:
    component = hass.data[DATA_INSTANCES][Platform.TODO]
    entity = component.get_entity("todo.itemized_shopping_list")
    assert entity is not None
    return entity


def _todo_registry_entry(hass, entry) -> er.RegistryEntry:
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    return next(item for item in entries if item.entity_id.startswith("todo."))


async def _setup_capabilities(hass, aioclient_mock, entry, capabilities: dict) -> None:
    integrations = load_json_fixture("integrations.json")
    integrations["capabilities"].update(capabilities)
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=integrations)
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _make_entity(
    hass,
    entry,
    *,
    shopping_payload: dict | None = None,
    summary_payload: dict | None = None,
    capabilities: dict | None = None,
) -> ItemizedShoppingListTodoEntity:
    entry.add_to_hass(hass)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))
    integration_payload = load_json_fixture("integrations.json")
    if capabilities:
        integration_payload["capabilities"].update(capabilities)
    integration = parse_integration_info(integration_payload)

    summary_coordinator = ItemizedCoordinator(hass, entry, client, integration)
    summary_coordinator.data = parse_summary(
        summary_payload or load_json_fixture("summary.json")
    )
    shopping_coordinator = ItemizedShoppingListCoordinator(
        hass, entry, client, integration
    )
    shopping_coordinator.data = parse_shopping_list(
        shopping_payload or load_json_fixture("shopping_list.json")
    )

    return ItemizedShoppingListTodoEntity(
        entry,
        client,
        shopping_coordinator,
        summary_coordinator,
        integration,
    )


async def test_todo_registration_and_identity(hass, setup_entry) -> None:
    """The todo entity is registered with the shared device and translated name."""
    entity = _todo_entity(hass)
    registry_entry = _todo_registry_entry(hass, setup_entry)

    assert registry_entry.unique_id == f"{setup_entry.entry_id}_shopping_list"
    assert registry_entry.translation_key == "shopping_list"
    assert registry_entry.has_entity_name is True
    assert entity.device_info is not None
    assert entity.device_info["identifiers"] == {(DOMAIN, setup_entry.entry_id)}
    assert entity.device_info["sw_version"] == "2.4.1"
    assert entity.device_info["configuration_url"] == BASE_URL
    assert hass.states.get("todo.itemized_shopping_list") is not None


async def test_todo_absent_without_shopping_list_read(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """No todo entity is registered when shopping_list.read is unavailable."""
    await _setup_capabilities(
        hass, aioclient_mock, mock_config_entry, {"shopping_list.read": False}
    )

    assert hass.states.get("todo.itemized_shopping_list") is None
    entries = er.async_entries_for_config_entry(
        er.async_get(hass), mock_config_entry.entry_id
    )
    assert not any(item.entity_id.startswith("todo.") for item in entries)
    assert mock_config_entry.runtime_data.shopping_list_coordinator is None


async def test_todo_item_mapping(hass, setup_entry) -> None:
    """Todo items map UID, summary, status, and descriptions."""
    items = _todo_entity(hass).todo_items

    assert items is not None
    assert [(item.uid, item.summary, item.status) for item in items] == [
        ("13", "Eggs", TodoItemStatus.NEEDS_ACTION),
        ("14", "Butter", TodoItemStatus.COMPLETED),
    ]
    assert items[0].description == "Low stock · need 2"
    assert items[1].description == "Manual · 1 ready to put away"
    assert hass.states.get("todo.itemized_shopping_list").state == "1"


async def test_all_todo_features(hass, setup_entry) -> None:
    """All three features are advertised when all capabilities are present."""
    features = _todo_entity(hass).supported_features

    assert features & TodoListEntityFeature.CREATE_TODO_ITEM
    assert features & TodoListEntityFeature.UPDATE_TODO_ITEM
    assert features & TodoListEntityFeature.DELETE_TODO_ITEM


@pytest.mark.parametrize(
    ("capability", "missing_feature"),
    [
        (CAPABILITY_SHOPPING_LIST_ADD, TodoListEntityFeature.CREATE_TODO_ITEM),
        (CAPABILITY_SHOPPING_LIST_CHECK, TodoListEntityFeature.UPDATE_TODO_ITEM),
        (CAPABILITY_SHOPPING_LIST_REMOVE, TodoListEntityFeature.DELETE_TODO_ITEM),
    ],
)
async def test_todo_features_follow_capabilities(
    hass, aioclient_mock, mock_config_entry, capability, missing_feature
) -> None:
    """A missing capability removes only its corresponding feature."""
    await _setup_capabilities(
        hass, aioclient_mock, mock_config_entry, {capability: False}
    )

    features = _todo_entity(hass).supported_features
    all_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
    )
    assert not features & missing_feature
    assert features == all_features & ~missing_feature


async def test_todo_items_reads_current_coordinator_data(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """todo_items always reflects the current coordinator payload."""
    entity = _make_entity(hass, mock_config_entry)
    assert [item.summary for item in entity.todo_items] == ["Eggs", "Butter"]

    entity.coordinator.data = parse_shopping_list({"items": []})

    assert entity.todo_items == []


async def test_create_existing_name_without_defaults(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Creating an existing name omits unset default identifiers."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        json={"item": load_json_fixture("shopping_list.json")["items"][0]},
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )

    await entity.async_create_todo_item(TodoItem(summary="  Eggs  "))

    post_call = aioclient_mock.mock_calls[0]
    assert post_call[0].lower() == "post"
    assert post_call[2] == {"name": "Eggs"}
    refreshed_paths = [
        str(call[1]).removeprefix(BASE_URL) for call in aioclient_mock.mock_calls
    ]
    assert refreshed_paths == [
        "/api/shopping-list",
        "/api/shopping-list",
        "/api/summary",
    ]


async def test_create_new_name_with_defaults(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Configured defaults are sent with a new product name."""
    entry = _entry(**{CONF_DEFAULT_CATEGORY_ID: 1, CONF_DEFAULT_LOCATION_ID: 2})
    entity = _make_entity(hass, entry)
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        json={"item": load_json_fixture("shopping_list.json")["items"][0]},
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )

    await entity.async_create_todo_item(TodoItem(summary="New product"))

    assert aioclient_mock.mock_calls[0][2] == {
        "name": "New product",
        "category_id": 1,
        "default_location_id": 2,
    }


async def test_create_new_name_without_defaults_is_actionable(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """A 422 without defaults raises guidance to configure them."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        status=422,
        json={"error": "A category is required for new products"},
    )

    with pytest.raises(HomeAssistantError) as err:
        await entity.async_create_todo_item(TodoItem(summary="New product"))

    message = str(err.value)
    assert "A category is required for new products" in message
    assert "Default Category" in message
    assert "Default Location" in message
    assert "Configure" in message


async def test_check_and_uncheck(hass, aioclient_mock, mock_config_entry) -> None:
    """Completed maps to checked true and needs-action to false."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.put(
        f"{BASE_URL}/api/shopping-list/13",
        json={
            "item": {
                **load_json_fixture("shopping_list.json")["items"][0],
                "checked": True,
            }
        },
    )
    aioclient_mock.put(
        f"{BASE_URL}/api/shopping-list/14",
        json={
            "item": {
                **load_json_fixture("shopping_list.json")["items"][1],
                "checked": False,
            }
        },
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )

    await entity.async_update_todo_item(
        TodoItem(uid="13", summary="Eggs", status=TodoItemStatus.COMPLETED)
    )
    assert aioclient_mock.mock_calls[0][0].lower() == "put"
    assert aioclient_mock.mock_calls[0][2] == {"checked": True}

    await entity.async_update_todo_item(
        TodoItem(uid="14", summary="Butter", status=TodoItemStatus.NEEDS_ACTION)
    )
    put_calls = [call for call in aioclient_mock.mock_calls if call[0].lower() == "put"]
    assert put_calls[1][2] == {"checked": False}


async def test_same_status_and_description_only_are_noops(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Reapplying status or editing only metadata sends no mutation."""
    entity = _make_entity(hass, mock_config_entry)

    await entity.async_update_todo_item(
        TodoItem(uid="13", summary="Eggs", status=TodoItemStatus.NEEDS_ACTION)
    )
    await entity.async_update_todo_item(
        TodoItem(
            uid="13",
            summary="Eggs",
            status=TodoItemStatus.NEEDS_ACTION,
            description="changed locally",
        )
    )

    assert aioclient_mock.mock_calls == []


async def test_update_rejects_rename(hass, aioclient_mock, mock_config_entry) -> None:
    """Changing a summary is rejected without contacting the server."""
    entity = _make_entity(hass, mock_config_entry)

    with pytest.raises(HomeAssistantError, match="Renaming"):
        await entity.async_update_todo_item(
            TodoItem(uid="13", summary="New Eggs", status=TodoItemStatus.NEEDS_ACTION)
        )

    assert aioclient_mock.mock_calls == []


async def test_update_unknown_uid(hass, aioclient_mock, mock_config_entry) -> None:
    """Unknown UIDs are rejected without contacting the server."""
    entity = _make_entity(hass, mock_config_entry)

    with pytest.raises(HomeAssistantError, match="Unknown"):
        await entity.async_update_todo_item(
            TodoItem(uid="999", summary="Missing", status=TodoItemStatus.COMPLETED)
        )

    assert aioclient_mock.mock_calls == []


async def test_delete_manual_item(hass, aioclient_mock, mock_config_entry) -> None:
    """Deleting a manual item removes it from the refreshed list."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/14",
        json={"ok": True, "still_on_list": False, "reason": None},
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json={"items": [load_json_fixture("shopping_list.json")["items"][0]]},
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )

    await entity.async_delete_todo_items(["14"])

    assert [item.summary for item in entity.todo_items] == ["Eggs"]
    paths = [str(call[1]).removeprefix(BASE_URL) for call in aioclient_mock.mock_calls]
    assert paths == ["/api/shopping-list/14", "/api/shopping-list", "/api/summary"]


async def test_delete_low_stock_item_remains(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Deleting a low-stock item leaves it visible after the refresh."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/13",
        json={"ok": True, "still_on_list": True, "reason": "low_stock"},
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )

    await entity.async_delete_todo_items(["13"])

    assert [item.summary for item in entity.todo_items] == ["Eggs", "Butter"]


async def test_delete_multiple_items(hass, aioclient_mock, mock_config_entry) -> None:
    """Every selected UID is deleted and the list refreshes once."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/13",
        json={"ok": True, "still_on_list": False, "reason": None},
    )
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/14",
        json={"ok": True, "still_on_list": False, "reason": None},
    )
    aioclient_mock.get(f"{BASE_URL}/api/shopping-list", json={"items": []})
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )

    await entity.async_delete_todo_items(["13", "14"])

    delete_paths = [
        str(call[1]).removeprefix(BASE_URL)
        for call in aioclient_mock.mock_calls
        if call[0].lower() == "delete"
    ]
    assert delete_paths == ["/api/shopping-list/13", "/api/shopping-list/14"]
    assert entity.todo_items == []
    assert (
        sum(
            str(call[1]).endswith("/api/shopping-list")
            for call in aioclient_mock.mock_calls
        )
        == 1
    )


async def test_delete_failure_keeps_loaded_items(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """A failed mutation raises and retains the last loaded entries."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.delete(f"{BASE_URL}/api/shopping-list/13", status=500)

    with pytest.raises(HomeAssistantError):
        await entity.async_delete_todo_items(["13"])

    assert [item.summary for item in entity.todo_items] == ["Eggs", "Butter"]


@pytest.mark.parametrize("status", [401, 500])
async def test_update_http_errors(
    hass, aioclient_mock, mock_config_entry, status: int
) -> None:
    """Auth and API failures during completion updates become HomeAssistantError."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.put(f"{BASE_URL}/api/shopping-list/13", status=status)

    with pytest.raises(HomeAssistantError):
        await entity.async_update_todo_item(
            TodoItem(uid="13", summary="Eggs", status=TodoItemStatus.COMPLETED)
        )


async def test_create_connection_error(hass, aioclient_mock, mock_config_entry) -> None:
    """Connection failures during creation become HomeAssistantError."""
    entity = _make_entity(hass, mock_config_entry)
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list", exc=aiohttp.ClientError("boom")
    )

    with pytest.raises(HomeAssistantError):
        await entity.async_create_todo_item(TodoItem(summary="Eggs"))
