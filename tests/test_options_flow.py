"""Tests for the itemized options flow."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.itemized.const import (
    CONF_API_TOKEN,
    CONF_DEFAULT_CATEGORY_ID,
    CONF_DEFAULT_LOCATION_ID,
    CONF_SCAN_INTERVAL,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from tests.helpers import API_TOKEN, BASE_URL, register_api_mocks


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


def _field(schema, name: str):
    for key in schema:
        if getattr(key, "schema", key) == name:
            return key
    raise KeyError(name)


async def test_options_form_defaults_and_sorted_selections(
    hass, aioclient_mock
) -> None:
    """The options form defaults to 300 and sorts by hierarchy_name."""
    entry = _entry()
    entry.add_to_hass(hass)
    register_api_mocks(aioclient_mock)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    schema = result["data_schema"].schema
    interval_key = _field(schema, CONF_SCAN_INTERVAL)
    assert interval_key.default() == DEFAULT_SCAN_INTERVAL

    category_selector = schema[_field(schema, CONF_DEFAULT_CATEGORY_ID)]
    assert category_selector.config["options"] == [
        {"value": "", "label": "None"},
        {"value": "1", "label": "Food"},
        {"value": "2", "label": "Food > Dairy"},
        {"value": "3", "label": "Household"},
    ]

    location_selector = schema[_field(schema, CONF_DEFAULT_LOCATION_ID)]
    assert location_selector.config["options"] == [
        {"value": "", "label": "None"},
        {"value": "3", "label": "Garage"},
        {"value": "1", "label": "Kitchen"},
        {"value": "2", "label": "Kitchen > Freezer"},
    ]


async def test_options_existing_selections_are_preserved(hass, aioclient_mock) -> None:
    """Existing saved selections are used as form defaults."""
    entry = _entry(
        **{
            CONF_SCAN_INTERVAL: 90,
            CONF_DEFAULT_CATEGORY_ID: 2,
            CONF_DEFAULT_LOCATION_ID: 2,
        }
    )
    entry.add_to_hass(hass)
    register_api_mocks(aioclient_mock)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = result["data_schema"].schema

    assert _field(schema, CONF_SCAN_INTERVAL).default() == 90
    category_key = _field(schema, CONF_DEFAULT_CATEGORY_ID)
    location_key = _field(schema, CONF_DEFAULT_LOCATION_ID)
    assert category_key.description["suggested_value"] == "2"
    assert location_key.description["suggested_value"] == "2"


async def test_options_save_numeric_ids(hass, aioclient_mock) -> None:
    """Select string values are stored back as numeric IDs."""
    entry = _entry()
    entry.add_to_hass(hass)
    register_api_mocks(aioclient_mock)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_SCAN_INTERVAL: 60,
            CONF_DEFAULT_CATEGORY_ID: "2",
            CONF_DEFAULT_LOCATION_ID: "3",
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_SCAN_INTERVAL: 60,
        CONF_DEFAULT_CATEGORY_ID: 2,
        CONF_DEFAULT_LOCATION_ID: 3,
    }


async def test_options_clear_selections(hass, aioclient_mock) -> None:
    """Empty select values omit the saved default IDs."""
    entry = _entry(
        **{
            CONF_SCAN_INTERVAL: 60,
            CONF_DEFAULT_CATEGORY_ID: 2,
            CONF_DEFAULT_LOCATION_ID: 2,
        }
    )
    entry.add_to_hass(hass)
    register_api_mocks(aioclient_mock)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_SCAN_INTERVAL: 120,
            CONF_DEFAULT_CATEGORY_ID: "",
            CONF_DEFAULT_LOCATION_ID: "",
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_SCAN_INTERVAL: 120}


@pytest.mark.parametrize("interval", [29, 0, 3601, 99999])
async def test_options_interval_bounds(hass, aioclient_mock, interval: int) -> None:
    """Intervals outside 30-3600 are rejected by the schema."""
    entry = _entry()
    entry.add_to_hass(hass)
    register_api_mocks(aioclient_mock)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_SCAN_INTERVAL: interval,
                CONF_DEFAULT_CATEGORY_ID: "",
                CONF_DEFAULT_LOCATION_ID: "",
            },
        )


@pytest.mark.parametrize("interval", [30, 3600])
async def test_options_interval_boundaries_accepted(
    hass, aioclient_mock, interval: int
) -> None:
    """The inclusive bounds are accepted."""
    entry = _entry()
    entry.add_to_hass(hass)
    register_api_mocks(aioclient_mock)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_SCAN_INTERVAL: interval,
            CONF_DEFAULT_CATEGORY_ID: "",
            CONF_DEFAULT_LOCATION_ID: "",
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SCAN_INTERVAL] == interval


@pytest.mark.parametrize("status", [401, 500])
async def test_options_metadata_failure_preserves_options(
    hass, aioclient_mock, status: int
) -> None:
    """Metadata failures redisplay the form without overwriting options."""
    entry = _entry(
        **{
            CONF_SCAN_INTERVAL: 60,
            CONF_DEFAULT_CATEGORY_ID: 2,
            CONF_DEFAULT_LOCATION_ID: 1,
        }
    )
    entry.add_to_hass(hass)
    aioclient_mock.get(f"{BASE_URL}/api/categories", status=status)
    aioclient_mock.get(f"{BASE_URL}/api/locations", status=status)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    expected_error = "invalid_auth" if status == 401 else "api_error"
    assert result["errors"] == {"base": expected_error}
    assert entry.options == {
        CONF_SCAN_INTERVAL: 60,
        CONF_DEFAULT_CATEGORY_ID: 2,
        CONF_DEFAULT_LOCATION_ID: 1,
    }

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_SCAN_INTERVAL: 90,
            CONF_DEFAULT_CATEGORY_ID: "",
            CONF_DEFAULT_LOCATION_ID: "",
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": expected_error}
    assert entry.options[CONF_SCAN_INTERVAL] == 60


async def test_options_update_reloads_entry(hass, aioclient_mock) -> None:
    """Saving options reloads the entry with the new interval."""
    entry = _entry()
    register_api_mocks(aioclient_mock)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.runtime_data.coordinator.update_interval == timedelta(
        seconds=DEFAULT_SCAN_INTERVAL
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_SCAN_INTERVAL: 30,
            CONF_DEFAULT_CATEGORY_ID: "",
            CONF_DEFAULT_LOCATION_ID: "",
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_SCAN_INTERVAL: 30}
    assert entry.state is not None
    assert entry.runtime_data.coordinator.update_interval == timedelta(seconds=30)
