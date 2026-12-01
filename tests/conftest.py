"""Shared pytest fixtures for the itemized integration tests."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.itemized.const import (
    CONF_API_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from tests.helpers import API_TOKEN, BASE_URL, register_api_mocks


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in every test."""
    yield


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a mock itemized config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=BASE_URL,
        unique_id=BASE_URL,
        data={
            CONF_URL: BASE_URL,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: True,
        },
    )


@pytest.fixture
async def setup_entry(hass: HomeAssistant, aioclient_mock, mock_config_entry):
    """Set up an itemized config entry with mocked API responses."""
    register_api_mocks(aioclient_mock)
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    return mock_config_entry
