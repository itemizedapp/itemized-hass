"""Tests for the itemized user config flow."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.itemized.const import (
    CONF_API_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from tests.helpers import API_TOKEN, BASE_URL, load_json_fixture


async def _start_flow(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def _submit(hass, flow_id, **overrides):
    data = {
        CONF_URL: BASE_URL,
        CONF_API_TOKEN: API_TOKEN,
        CONF_VERIFY_SSL: True,
    }
    data.update(overrides)
    return await hass.config_entries.flow.async_configure(flow_id, data)


async def test_user_flow_success(hass, aioclient_mock) -> None:
    """A compatible server creates an entry with normalized identity."""
    aioclient_mock.get(
        f"{BASE_URL}/api/integrations",
        json=load_json_fixture("integrations.json"),
    )

    result = await _start_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await _submit(hass, result["flow_id"], **{CONF_URL: f"  {BASE_URL}/// "})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == BASE_URL
    assert result["data"] == {
        CONF_URL: BASE_URL,
        CONF_API_TOKEN: API_TOKEN,
        CONF_VERIFY_SSL: True,
    }

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].unique_id == BASE_URL


async def test_user_flow_ssl_can_be_disabled(hass, aioclient_mock) -> None:
    """SSL verification is configurable and stored."""
    aioclient_mock.get(
        f"{BASE_URL}/api/integrations",
        json=load_json_fixture("integrations.json"),
    )

    result = await _start_flow(hass)
    result = await _submit(hass, result["flow_id"], **{CONF_VERIFY_SSL: False})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_VERIFY_SSL] is False


@pytest.mark.parametrize("url", ["", "itemized.example.com", "ftp://host"])
async def test_user_flow_invalid_url(hass, aioclient_mock, url: str) -> None:
    """Invalid URLs are rejected without making a request."""
    result = await _start_flow(hass)
    result = await _submit(hass, result["flow_id"], **{CONF_URL: url})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_url"}
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize("status", [401, 403])
async def test_user_flow_invalid_auth(hass, aioclient_mock, status: int) -> None:
    """Rejected credentials report invalid_auth."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=status)

    result = await _start_flow(hass)
    result = await _submit(hass, result["flow_id"])

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


@pytest.mark.parametrize("exc", [aiohttp.ClientError("boom"), TimeoutError()])
async def test_user_flow_cannot_connect(hass, aioclient_mock, exc: Exception) -> None:
    """Connection failures report cannot_connect."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", exc=exc)

    result = await _start_flow(hass)
    result = await _submit(hass, result["flow_id"])

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_incompatible_version(hass, aioclient_mock) -> None:
    """Unsupported API versions report incompatible_version."""
    payload = load_json_fixture("integrations.json")
    payload["api_version"] = "2"
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)

    result = await _start_flow(hass)
    result = await _submit(hass, result["flow_id"])

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "incompatible_version"}


async def test_user_flow_missing_capability(hass, aioclient_mock) -> None:
    """Missing capabilities report incompatible_version."""
    payload = load_json_fixture("integrations.json")
    payload["capabilities"]["summary.next_item_id"] = False
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)

    result = await _start_flow(hass)
    result = await _submit(hass, result["flow_id"])

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "incompatible_version"}


async def test_user_flow_api_error(hass, aioclient_mock) -> None:
    """Other API failures report api_error."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=500)

    result = await _start_flow(hass)
    result = await _submit(hass, result["flow_id"])

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "api_error"}


async def test_user_flow_duplicate_normalized_url(hass, aioclient_mock) -> None:
    """A URL that normalizes to an existing entry aborts setup."""
    MockConfigEntry(
        domain=DOMAIN,
        title=BASE_URL,
        unique_id=BASE_URL,
        data={
            CONF_URL: BASE_URL,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: True,
        },
    ).add_to_hass(hass)

    result = await _start_flow(hass)
    result = await _submit(hass, result["flow_id"], **{CONF_URL: f"{BASE_URL}///"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert aioclient_mock.call_count == 0
