"""Tests for the itemized expiration calendar."""

from __future__ import annotations

from datetime import date, datetime

import aiohttp
import pytest
from homeassistant.components.calendar import CalendarEntity
from homeassistant.const import Platform
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.util import dt as dt_util

from custom_components.itemized.const import DOMAIN
from tests.helpers import BASE_URL, load_json_fixture


def _calendar_entity(hass) -> CalendarEntity:
    component = hass.data[DATA_INSTANCES][Platform.CALENDAR]
    entity = component.get_entity("calendar.itemized_expirations")
    assert entity is not None
    return entity


def _calendar_registry_entry(hass, entry) -> er.RegistryEntry:
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    return next(item for item in entries if item.entity_id.startswith("calendar."))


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


async def test_calendar_registration_and_identity(hass, setup_entry) -> None:
    """The calendar is registered with the shared device and translated name."""
    entity = _calendar_entity(hass)
    registry_entry = _calendar_registry_entry(hass, setup_entry)

    assert registry_entry.unique_id == f"{setup_entry.entry_id}_expirations"
    assert registry_entry.translation_key == "expirations"
    assert registry_entry.has_entity_name is True
    assert entity.device_info is not None
    assert entity.device_info["identifiers"] == {(DOMAIN, setup_entry.entry_id)}
    assert entity.device_info["sw_version"] == "2.4.1"
    assert entity.device_info["configuration_url"] == BASE_URL
    assert hass.states.get("calendar.itemized_expirations") is not None


async def test_calendar_absent_without_items_capability(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """No calendar is registered when items.list is unavailable."""
    await _setup_capabilities(
        hass, aioclient_mock, mock_config_entry, {"items.list": False}
    )

    assert hass.states.get("calendar.itemized_expirations") is None
    entries = er.async_entries_for_config_entry(
        er.async_get(hass), mock_config_entry.entry_id
    )
    assert not any(item.entity_id.startswith("calendar.") for item in entries)


async def test_event_uses_earliest_cached_due_date(hass, setup_entry) -> None:
    """event selects the earliest due date from due-soon and overdue products."""
    entity = _calendar_entity(hass)

    event = entity.event

    assert event is not None
    assert event.summary == "Yogurt"
    assert event.start == date(2026, 11, 1)
    assert event.end == date(2026, 11, 2)
    assert event.all_day is True


async def test_event_is_none_without_dates(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """event is None when no cached product has a due date."""
    summary = load_json_fixture("summary.json")
    summary["due_soon_products"][0]["next_due_on_date"] = None
    for product in summary["overdue_products"]:
        product["next_due_on_date"] = None

    integrations = load_json_fixture("integrations.json")
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=integrations)
    aioclient_mock.get(f"{BASE_URL}/api/summary", json=summary)
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert _calendar_entity(hass).event is None


async def test_get_events_uses_inclusive_range_and_converts(
    hass, setup_entry, aioclient_mock
) -> None:
    """Events are requested with inclusive date bounds and converted to all-day."""
    url = (
        f"{BASE_URL}/api/items?status=in_stock"
        "&due_after=2026-11-01&due_before=2026-12-01"
    )
    aioclient_mock.get(url, json=load_json_fixture("items.json"))
    entity = _calendar_entity(hass)

    events = await entity.async_get_events(
        hass,
        datetime(2026, 11, 1, tzinfo=dt_util.DEFAULT_TIME_ZONE),
        datetime(2026, 12, 1, tzinfo=dt_util.DEFAULT_TIME_ZONE),
    )

    assert str(aioclient_mock.mock_calls[-1][1]) == url
    assert len(events) == 2

    milk = events[0]
    assert milk.summary == "Milk"
    assert milk.start == date(2026, 12, 2)
    assert milk.end == date(2026, 12, 3)
    assert milk.all_day is True
    assert milk.location == "Kitchen > Fridge"
    assert "2026-12-02" in (milk.description or "")
    assert "in stock" in (milk.description or "").lower()

    yogurt = events[1]
    assert yogurt.summary == "Yogurt"
    assert yogurt.start == date(2026, 11, 1)
    assert yogurt.end == date(2026, 11, 2)
    assert yogurt.location is None


async def test_get_events_converts_to_local_dates(
    hass, setup_entry, aioclient_mock
) -> None:
    """UTC request datetimes are converted to local calendar dates."""
    url = (
        f"{BASE_URL}/api/items?status=in_stock"
        "&due_after=2026-11-01&due_before=2026-11-30"
    )
    aioclient_mock.get(url, json={"items": []})

    start_local = datetime(2026, 11, 1, 23, 30, tzinfo=dt_util.DEFAULT_TIME_ZONE)
    end_local = datetime(2026, 11, 30, 23, 30, tzinfo=dt_util.DEFAULT_TIME_ZONE)
    events = await _calendar_entity(hass).async_get_events(
        hass,
        start_local.astimezone(dt_util.UTC),
        end_local.astimezone(dt_util.UTC),
    )

    assert events == []
    assert str(aioclient_mock.mock_calls[-1][1]) == url


async def test_get_events_empty(hass, setup_entry, aioclient_mock) -> None:
    """An empty item response produces an empty event list."""
    url = (
        f"{BASE_URL}/api/items?status=in_stock"
        "&due_after=2026-11-01&due_before=2026-12-01"
    )
    aioclient_mock.get(url, json={"items": []})

    events = await _calendar_entity(hass).async_get_events(
        hass,
        datetime(2026, 11, 1, tzinfo=dt_util.DEFAULT_TIME_ZONE),
        datetime(2026, 12, 1, tzinfo=dt_util.DEFAULT_TIME_ZONE),
    )

    assert events == []


@pytest.mark.parametrize("status", [401, 500])
async def test_get_events_http_error(
    hass, setup_entry, aioclient_mock, status: int
) -> None:
    """HTTP failures become HomeAssistantError."""
    url = (
        f"{BASE_URL}/api/items?status=in_stock"
        "&due_after=2026-11-01&due_before=2026-12-01"
    )
    aioclient_mock.get(url, status=status)

    with pytest.raises(HomeAssistantError):
        await _calendar_entity(hass).async_get_events(
            hass,
            datetime(2026, 11, 1, tzinfo=dt_util.DEFAULT_TIME_ZONE),
            datetime(2026, 12, 1, tzinfo=dt_util.DEFAULT_TIME_ZONE),
        )


async def test_get_events_connection_error(hass, setup_entry, aioclient_mock) -> None:
    """Connection failures become HomeAssistantError."""
    url = (
        f"{BASE_URL}/api/items?status=in_stock"
        "&due_after=2026-11-01&due_before=2026-12-01"
    )
    aioclient_mock.get(url, exc=aiohttp.ClientError("boom"))

    with pytest.raises(HomeAssistantError):
        await _calendar_entity(hass).async_get_events(
            hass,
            datetime(2026, 11, 1, tzinfo=dt_util.DEFAULT_TIME_ZONE),
            datetime(2026, 12, 1, tzinfo=dt_util.DEFAULT_TIME_ZONE),
        )
