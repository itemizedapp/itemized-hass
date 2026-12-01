"""Tests for itemized summary sensors and device metadata."""

from __future__ import annotations

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.itemized.const import DOMAIN
from tests.helpers import BASE_URL


def _entity_entries(hass, entry) -> dict[str, er.RegistryEntry]:
    registry = er.async_get(hass)
    return {
        entity.unique_id: entity
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if entity.entity_id.startswith("sensor.")
    }


async def test_all_sensor_states(hass, setup_entry) -> None:
    """Every summary sensor reports its count and state class."""
    entries = _entity_entries(hass, setup_entry)

    expected = {
        "due_soon": 1,
        "overdue": 2,
        "shopping_list": 2,
        "in_stock_items": 12,
    }

    assert set(entries) == {f"{setup_entry.entry_id}_{key}" for key in expected}

    for key, value in expected.items():
        entity = entries[f"{setup_entry.entry_id}_{key}"]
        state = hass.states.get(entity.entity_id)
        assert state is not None
        assert state.state == str(value)
        assert state.attributes["state_class"] == "measurement"
        assert (
            key.replace("_", " ").lower() in state.attributes["friendly_name"].lower()
        )


async def test_product_attributes(hass, setup_entry) -> None:
    """Product lists are projected to lightweight dictionaries."""
    entries = _entity_entries(hass, setup_entry)

    due_soon = hass.states.get(entries[f"{setup_entry.entry_id}_due_soon"].entity_id)
    assert due_soon.attributes["products"] == [
        {
            "id": 10,
            "name": "Milk",
            "next_due_on_date": "2026-12-02",
            "next_item_id": 1001,
        }
    ]

    overdue = hass.states.get(entries[f"{setup_entry.entry_id}_overdue"].entity_id)
    assert overdue.attributes["products"] == [
        {
            "id": 11,
            "name": "Yogurt",
            "next_due_on_date": "2026-11-01",
            "next_item_id": 1002,
        },
        {
            "id": 12,
            "name": "Bread",
            "next_due_on_date": "2026-11-15",
            "next_item_id": None,
        },
    ]

    shopping = hass.states.get(
        entries[f"{setup_entry.entry_id}_shopping_list"].entity_id
    )
    assert shopping.attributes["products"] == [
        {
            "id": 13,
            "name": "Eggs",
            "next_due_on_date": None,
            "next_item_id": None,
        },
        {
            "id": 14,
            "name": "Butter",
            "next_due_on_date": None,
            "next_item_id": None,
        },
    ]


async def test_in_stock_sensor_has_no_products_attribute(hass, setup_entry) -> None:
    """The in-stock sensor exposes only its count."""
    entries = _entity_entries(hass, setup_entry)
    state = hass.states.get(entries[f"{setup_entry.entry_id}_in_stock_items"].entity_id)

    assert state.state == "12"
    assert "products" not in state.attributes


async def test_shared_device_identity(hass, setup_entry) -> None:
    """All entities share one device with URL and software version."""
    entries = _entity_entries(hass, setup_entry)
    device_ids = {entry.device_id for entry in entries.values()}
    assert len(device_ids) == 1

    device = dr.async_get(hass).async_get(next(iter(device_ids)))
    assert device is not None
    assert device.identifiers == {(DOMAIN, setup_entry.entry_id)}
    assert device.name == "itemized"
    assert device.configuration_url == BASE_URL
    assert device.sw_version == "2.4.1"

    for entity in entries.values():
        assert entity.has_entity_name is True
        assert entity.unique_id.startswith(setup_entry.entry_id)
